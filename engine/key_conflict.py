"""Prove that conjuncts of a target disagree on the same declared relation key."""

from collections import defaultdict


def keyed_rows(engine, binders, guard):
    """Index a membership by each declared key, or a vacancy by its selected key."""
    if len(guard) not in (3, 4) or guard[0] not in (2, 8):
        return
    op, relation = guard[:2]
    if type(relation) is not int or relation not in engine.rels:
        return
    sorts, _, keys = engine.rels[relation]
    if not keys:
        return
    if op == 8:
        if len(guard) != 4 or type(guard[2]) is not int or not 0 <= guard[2] < len(keys):
            return
        keys = [keys[guard[2]]]
    elif len(guard) != 3:
        return
    for key in keys:
        if (not isinstance(key, (list, tuple)) or not key
                or any(type(p) is not int or not 0 <= p < len(sorts) for p in key)):
            continue
        columns = key if op == 8 else range(len(sorts))
        terms = guard[-1]
        if not isinstance(terms, (list, tuple)) or len(terms) != len(columns):
            continue
        row = []
        for term, col in zip(terms, columns):
            if not isinstance(term, (list, tuple)) or len(term) != 2 or type(term[1]) is not int:
                break
            kind, value = term
            if kind == 0 and value in engine.sort.get(sorts[col], ()):
                row.append((0, value))
            elif kind == 1 and 0 <= value < len(binders) and binders[value] in engine.sort:
                row.append((1, value))
            else:
                break
        else:
            key_terms = tuple(row) if op == 8 else tuple(row[p] for p in key)
            yield (relation, tuple(key), key_terms), None if op == 8 else row


def key_conflicts(engine, binders, indexed_guards):
    """Yield the cited indices and the model constraint they establish."""
    groups = defaultdict(list)
    inequalities = []
    for index, guard in indexed_guards:
        if not isinstance(guard, (list, tuple)) or not guard:
            continue
        if guard[0] == 9 and len(guard) == 3:
            if all(isinstance(t, (list, tuple)) and len(t) == 2 and
                   all(type(v) is int for v in t) for t in guard[1:]):
                inequalities.append((index, tuple(guard[1]), tuple(guard[2])))
        else:
            for key, row in keyed_rows(engine, binders, guard):
                groups[key].append((index, row))

    for (relation, key, _), rows in groups.items():
        if len(rows) < 2:
            continue
        facts = [(i, row) for i, row in rows if row is not None]
        if not facts:
            continue
        vacancy = next((i for i, row in rows if row is None), None)
        if vacancy is not None:
            yield sorted((facts[0][0], vacancy)), relation, key, "occupied and vacant"
        if len(facts) < 2:
            continue
        # Only terms in the same column can distinguish two tuples with this key.
        for col in range(len(facts[0][1])):
            if col in key:
                continue
            occurrences = {row[col]: i for i, row in facts}
            if len(occurrences) < 2:
                continue
            constants = [i for (kind, _), i in occurrences.items() if kind == 0]
            if len(constants) >= 2:
                yield sorted(constants[:2]), relation, key, "distinct tuples"
            for k, a, b in inequalities:
                if a != b and (a[0] or b[0]) and a in occurrences and b in occurrences:
                    yield [*sorted((occurrences[a], occurrences[b])), k], relation, key, "distinct tuples"


def check_key_conflict(engine, target, proof):
    binders, guards = target
    if (not isinstance(proof, list) or len(proof) not in (2, 3)
            or any(type(i) is not int or not 0 <= i < len(guards) for i in proof)
            or len(set(proof)) != len(proof) or proof[0] >= proof[1]):
        raise ValueError("KEY_CONFLICT_INDICES")
    # Recheck exactly the cited conditions, including the optional inequality.
    for conflict in key_conflicts(engine, binders, ((i, guards[i]) for i in proof)):
        if conflict[0] == proof:
            return conflict
    raise ValueError("KEY_CONFLICT_CONDITIONS")
