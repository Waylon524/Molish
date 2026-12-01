"""Bound a marked population by the resource end of a keyed binary relation."""

from bipartite import matching_cover
from count_bound import required_members
from finite import cbor
from member_count import LOCAL


def capacity_checks(engine, proof=None):
    checks = 2 + len(engine.rules)  # Key and threshold, initial coverage, then every rule.
    if isinstance(proof, list) and len(proof) == 8:
        static, _, left, right = proof[4:]
        if type(static) is not int or not isinstance(left, list) or not isinstance(right, list):
            raise ValueError("CAPACITY_BOUND_FORMAT")
        # Initial inclusion, writers, each static edge, and each cover vertex.
        checks += 1 + len(engine.rules) + len(engine.static_by_relation.get(static, ())) + len(left) + len(right)
    return checks


def resource_capacity(engine, sort, relation, position):
    entry = engine.rels.get(relation)
    if entry is None or position not in (0, 1):
        return None
    types, _, keys = entry
    other = 1 - position
    if len(types) == 2 and types[position] == sort and [other] in keys:
        return len(engine.sort[types[other]])
    return None


def marker_for(engine, sort, atom):
    op, relation, terms = atom
    if op == 2 and terms == [LOCAL] and engine.rels[relation][0] == [sort]:
        return relation
    return None


def covered_initially(engine, start, marker, relation, position):
    marked = {args[0] for r, args in engine.facts(start, marker) if r == marker}
    supported = {args[position] for r, args in engine.facts(start, relation) if r == relation}
    return marked <= supported


def endpoints(records, op, relation, position):
    # Identical symbolic terms have the same value under every rule binding.
    return {tuple(row[2][position]) for row in records if row[0] == op and row[1] == relation}


def rules_preserve_coverage(engine, marker, relation, position):
    for _, guards, effects in engine.rules.values():
        marked = endpoints(effects, 1, marker, 0)
        lost = endpoints(effects, 2, relation, position)
        if not (marked or lost):
            continue
        supported = endpoints(effects, 1, relation, position)
        if not lost:
            # A positive pre-state row survives when no row of this relation
            # is removed. Different parameter names could alias at runtime.
            supported.update(endpoints(guards, 2, relation, position))
        if not marked.issubset(supported):
            return False
        if lost and not lost.issubset(supported | endpoints(effects, 2, marker, 0)):
            return False
    return True


def capacity_sources(engine, targets):
    for i, guard, minimum in targets:
        _, sort, predicates, _, _ = guard
        for j, atom in enumerate(predicates):
            marker = marker_for(engine, sort, atom)
            if marker is None:
                continue
            for relation, (types, _, _) in engine.rels.items():
                if len(types) != 2:
                    continue
                for position in (0, 1):
                    upper = resource_capacity(engine, sort, relation, position)
                    if upper is not None:
                        yield [i, j, relation, position], marker, minimum, upper


def compatible_types(engine, relation, position, static, static_position):
    entry = engine.rels.get(static)
    if entry is None or entry[1] != 0 or static_position not in (0, 1):
        return False
    types = engine.rels[relation][0]
    return entry[0] == (types if position == static_position else types[::-1])


def pairs_stay_compatible(engine, start, relation, static, reverse):
    # Establish inclusion in the immutable table, then prove that every insertion preserves it.
    for rid, row in engine.facts(start, relation):
        if rid == relation and (static, row[::-1] if reverse else row) not in engine.static:
            return False
    for _, guards, effects in engine.rules.values():
        for op, rid, *payload in effects:
            if op != 1 or rid != relation:
                continue
            terms, = payload
            if reverse:
                terms = terms[::-1]
            if [2, static, terms] in guards:
                continue
            if all(kind == 0 for kind, _ in terms) and (static, tuple(v for _, v in terms)) in engine.static:
                continue
            return False
    return True


def find_capacity_bound(engine, start, targets, checks_left, bytes_left):
    base_cost = capacity_checks(engine)
    if checks_left < base_cost:
        return None
    for proof, marker, minimum, upper in capacity_sources(engine, targets):
        _, _, relation, position = proof
        if upper < minimum and len(cbor([start, 8, proof])) <= bytes_left:
            if (covered_initially(engine, start, marker, relation, position)
                    and rules_preserve_coverage(engine, marker, relation, position)):
                return proof
            checks_left -= base_cost
            if checks_left < base_cost:
                return None
    for prefix, marker, minimum, upper in capacity_sources(engine, targets):
        _, _, relation, position = prefix
        if upper < minimum:
            continue
        for static, (types, mode, _) in engine.rels.items():
            if mode != 0 or len(types) != 2:
                continue
            for side in (0, 1):
                proof = [*prefix, static, side, [], []]
                if not compatible_types(engine, relation, position, static, side):
                    continue
                cost = capacity_checks(engine, proof)
                if cost > checks_left:
                    continue
                checks_left -= cost
                if not (pairs_stay_compatible(engine, start, relation, static, position != side)
                        and covered_initially(engine, start, marker, relation, position)
                        and rules_preserve_coverage(engine, marker, relation, position)):
                    continue
                edges = engine.static_by_relation.get(static, ())
                cover = matching_cover(((row[side], row[1-side]) for row in edges), limit=8 * cost)
                if cover is None:
                    continue
                _, left, right = cover
                if len(left) + len(right) >= minimum or len(left) + len(right) > checks_left:
                    continue
                proof[6:] = [left, right]
                if len(cbor([start, 8, proof])) <= bytes_left:
                    return proof
    return None


def check_capacity_bound(engine, start, guards, proof):
    if (not isinstance(proof, list) or len(proof) not in (4, 8)
            or any(type(v) is not int for v in proof[:6])):
        raise ValueError("CAPACITY_BOUND_FORMAT")
    i, j, relation, position = proof[:4]
    if not 0 <= i < len(guards):
        raise ValueError("CAPACITY_BOUND_TARGET")
    guard = guards[i]
    minimum = required_members(guard)
    if minimum is None or not 0 <= j < len(guard[2]):
        raise ValueError("CAPACITY_BOUND_TARGET")
    marker = marker_for(engine, guard[1], guard[2][j])
    upper = resource_capacity(engine, guard[1], relation, position)
    if marker is None or upper is None:
        raise ValueError("CAPACITY_BOUND_KEY_OR_THRESHOLD")
    if len(proof) == 8:
        static, side, left, right = proof[4:]
        if not compatible_types(engine, relation, position, static, side):
            raise ValueError("CAPACITY_BOUND_STATIC")
        types = engine.rels[static][0]
        for vertices, sort in ((left, types[side]), (right, types[1-side])):
            if (not isinstance(vertices, list) or any(type(v) is not int or v not in engine.sort[sort] for v in vertices)
                    or vertices != sorted(set(vertices))):
                raise ValueError("CAPACITY_BOUND_VERTICES")
        left_set, right_set = set(left), set(right)
        if any(row[side] not in left_set and row[1-side] not in right_set
               for row in engine.static_by_relation.get(static, ())):
            raise ValueError("CAPACITY_BOUND_UNCOVERED_EDGE")
        if not pairs_stay_compatible(engine, start, relation, static, position != side):
            raise ValueError("CAPACITY_BOUND_INCLUSION")
        upper = len(left) + len(right)
    if upper >= minimum:
        raise ValueError("CAPACITY_BOUND_KEY_OR_THRESHOLD")
    if not covered_initially(engine, start, marker, relation, position):
        raise ValueError("CAPACITY_BOUND_INITIAL")
    if not rules_preserve_coverage(engine, marker, relation, position):
        raise ValueError("CAPACITY_BOUND_RULE")
    return i, j, relation, position, upper, *proof[4:]
