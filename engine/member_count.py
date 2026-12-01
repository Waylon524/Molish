"""Finite current-state member counts. A count-local term is scoped to its predicate."""

from operator import eq, ne, lt, le, gt, ge

OP = 12
VERSION = 11
COMPARE = (eq, ne, lt, le, gt, ge)
LOCAL = [2, 0]


def has_member_count(target):
    return any(guard[0] == OP for guard in target[1])


def map_member_terms(guard, substitute_term):
    op, sort, atoms, comparison, threshold = guard
    mapped = [[test, relation, [term if term == LOCAL else substitute_term(term) for term in terms]]
              for test, relation, terms in atoms]
    return [op, sort, mapped, comparison, threshold]


def validate_member_count(engine, binders, guard):
    if len(guard) != 5:
        raise ValueError("MEMBER_COUNT")
    _, sort, atoms, comparison, threshold = guard
    if (type(sort) is not int or sort not in engine.sort or type(comparison) is not int
            or comparison not in range(6) or type(threshold) is not int or not 0 <= threshold < 2**32
            or not isinstance(atoms, list) or not atoms):
        raise ValueError("MEMBER_COUNT")
    for atom in atoms:
        if (not isinstance(atom, list) or len(atom) != 3 or atom[0] not in (2, 3)
                or type(atom[1]) is not int or atom[1] not in engine.rels):
            raise ValueError("MEMBER_PREDICATE")
        types = engine.rels[atom[1]][0]
        terms = atom[2]
        if not isinstance(terms, list) or len(terms) != len(types) or LOCAL not in terms:
            raise ValueError("MEMBER_PREDICATE")
        for term, expected in zip(terms, types):
            if not isinstance(term, list) or len(term) != 2 or any(type(v) is not int for v in term):
                raise ValueError("MEMBER_TERM")
            kind, value = term
            if (term == LOCAL and sort == expected
                    or kind == 0 and value in engine.sort[expected]
                    or kind == 1 and 0 <= value < len(binders) and binders[value] == expected):
                continue
            raise ValueError("MEMBER_TYPE")
    if any(left >= right for left, right in zip(atoms, atoms[1:])):
        raise ValueError("MEMBER_PREDICATE_ORDER")


def member_total(engine, state, guard, binding):
    _, sort, atoms, _, _ = guard
    # A default enum value can require the absence of several non-default markers.
    # Index dynamic facts only once for all members and predicates in this count.
    dynamic = set(state[1]) if any(engine.rels[atom[1]][1] for atom in atoms) else ()
    tests = []
    for op, relation, terms in atoms:
        facts = engine.static if engine.rels[relation][1] == 0 else dynamic
        values = [None if term == LOCAL else engine.args([term], binding)[0] for term in terms]
        tests.append((op == 2, facts, relation, values))
    return sum(all(((relation, tuple(member if v is None else v for v in values)) in facts) == present
                   for present, facts, relation, values in tests)
               for member in engine.sort[sort])
