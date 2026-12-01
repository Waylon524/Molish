"""Prove an upper bound on a finite member count from individual exclusions."""

from finite import cbor
from member_count import LOCAL, OP
from proof_chain import blocked_roots, check_blocked


def required_members(guard):
    if guard[0] == OP:
        _, _, _, comparison, threshold = guard
        if comparison in (0, 5):  # == or >=
            return threshold
        if comparison == 4:  # >
            return threshold + 1
    return None


def member_guard(predicate, member):
    op, relation, terms = predicate
    if any(term[0] == 1 for term in terms):
        return None  # An outer query variable might take another value.
    return [op, relation, [[0, member] if term == LOCAL else term for term in terms]]


def count_bound_checks(rows):
    # One final comparison, one root per member and one check per prerequisite.
    return 1 + sum(len(row) - 1 for row in rows)


def find_count_bound(index, start, targets, checks_left, bytes_left):
    cases = {}
    for position, guard, minimum in targets:
        members = index.engine.sort[guard[1]]
        needed = max(0, len(members) - minimum + 1)
        if needed == 0:
            proof = [position, []]
            if checks_left and len(cbor([start, 7, proof])) <= bytes_left:
                return proof
        elif needed <= min(len(members), checks_left - 1):
            cases[position] = (members, guard[2], needed)
    if not cases:
        return None

    # Named interventions often identify a short proof. Every exclusion is
    # still derived from the rules, even for a member named by an intervention.
    named = {v for bindings in index.excluded.values() for binding in bindings for v in binding}
    excluded = {position: {} for position in cases}

    def roots():
        for position, (members, predicates, needed) in cases.items():
            usable = [(i, pred) for i, pred in enumerate(predicates) if all(t[0] != 1 for t in pred[2])]
            if not usable:
                continue
            for member in sorted(members, key=lambda m: (m not in named, m)):
                if len(excluded[position]) == needed:
                    break
                for i, predicate in usable:
                    if member in excluded[position]:
                        break
                    yield (position, member, i), index.atom(member_guard(predicate, member), {})

    for (position, member, i), lemmas in blocked_roots(index, start, roots(), checks_left - 1):
        rows = excluded[position]
        rows[member] = [member, i, *lemmas]
        if len(rows) == cases[position][2]:
            proof = [position, list(rows.values())]
            if count_bound_checks(proof[1]) <= checks_left and len(cbor([start, 7, proof])) <= bytes_left:
                return proof
    return None


def check_count_bound(index, start, guards, proof, checks_left):
    if not isinstance(proof, list) or len(proof) != 2:
        raise ValueError("COUNT_BOUND_FORMAT")
    position, rows = proof
    if (type(position) is not int or not 0 <= position < len(guards) or not isinstance(rows, list)
            or any(not isinstance(row, list) or len(row) < 2 for row in rows)):
        raise ValueError("COUNT_BOUND_FORMAT")
    guard = guards[position]
    minimum = required_members(guard)
    if minimum is None or count_bound_checks(rows) > checks_left:
        raise ValueError("COUNT_BOUND_TARGET_OR_BUDGET")
    members = index.engine.sort[guard[1]]
    upper = len(members) - len(rows)
    if upper >= minimum:
        raise ValueError("COUNT_BOUND_INSUFFICIENT")
    seen, excluded = set(), []
    for member, i, *lemmas in rows:
        if (type(member) is not int or member not in members or member in seen
                or type(i) is not int or not 0 <= i < len(guard[2])):
            raise ValueError("COUNT_BOUND_MEMBER")
        root = member_guard(guard[2][i], member)
        if root is None:
            raise ValueError("COUNT_BOUND_FREE_VARIABLE")
        seen.add(member)
        excluded.append((member, i, check_blocked(index, start, root, lemmas)))
    return position, upper, excluded
