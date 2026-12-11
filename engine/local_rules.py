"""Specialize connected next() guards against a finite, immutable track.

Only the joined site parameters become constants. Remaining parameters still
use the standard MolIR solver and its original binding-check accounting.
"""

from itertools import groupby

from finite import C, V, template
from member_count import OP as COUNT_MEMBERS, map_member_terms


def track_bindings(guards, domains, tracks):
    # Start at one edge, then follow connected edges through the track indexes.
    # Independent components remain guards to avoid multiplying their windows.
    pending = [g for g in guards if g[0] == 4 and g[1][0] == 0 and any(t[0] for t in g[2:])]
    if not pending:
        return [{}], []
    joined, variables, rows = [], set(), [{}]
    while pending:
        edge = next((g for g in pending if not joined or
                     any(t[0] and t[1] in variables for t in g[2:])), None)
        if edge is None:
            break
        pending.remove(edge)
        joined.append(edge)
        _, (_, track), left, right = edge
        forward, backward = tracks[track]
        matches = []
        for row in rows:
            def value(term):
                return row.get(term[1]) if term[0] else term[1]
            a, b = value(left), value(right)
            if a is not None:
                pairs = [(a, forward[a])] if a in forward else []
            elif b is not None:
                pairs = [(backward[b], b)] if b in backward else []
            else:
                pairs = forward.items()
            for x, y in pairs:
                binding = row.copy()
                for (variable, index), site in zip((left, right), (x, y)):
                    if variable:
                        if site not in domains[index] or binding.setdefault(index, site) != site:
                            break
                    elif site != index:
                        break
                else:
                    matches.append(binding)
        rows = matches
        variables.update(t[1] for t in edge[2:] if t[0])
    return rows, joined


def lower_rules(rules, sorts, paths):
    tracks = {track: (dict(zip(sites, sites[1:])), dict(zip(sites[1:], sites))) for track, sites in paths}
    records, origins = [], {}
    for name, (source, _) in rules.items():
        _, _, binders, guards, effects, _ = source
        rows, joined = track_bindings(guards, [sorts[s] for s in binders], tracks)
        for row in rows:
            free = [i for i in range(len(binders)) if i not in row]
            terms = [C(row[i]) if i in row else V(free.index(i)) for i in range(len(binders))]

            def substitute(op, effect):
                if op[0] in (0, 7) or (effect and op[0] == 3):
                    return op
                def term(t):
                    return terms[t[1]] if t[0] else t
                if op[0] == COUNT_MEMBERS:
                    result = map_member_terms(op, term)
                    result[2] = [atom for atom, _ in groupby(sorted(result[2]))]
                    return result
                if op[0] in (4, 9):
                    return [op[0], *map(term, op[1:])]
                return [*op[:-1], list(map(term, op[-1]))]

            def rewrite(ops, effect=False):
                result = []
                for op in ops:
                    item = substitute(op, effect)
                    if item not in result:
                        result.append(item)
                return result

            rid = len(records) + 1
            records.append(template(rid, [binders[i] for i in free],
                                    rewrite(g for g in guards if g not in joined), rewrite(effects, True)))
            origins[rid] = (name, terms)
    return records, origins
