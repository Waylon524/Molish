"""Recognise permutations of independent members for concrete witness search."""

from collections import Counter, defaultdict

from member_count import OP as COUNT_MEMBERS


def member_state_key(engine, start, target, forbidden, state_budget):
    """Return an orbit key for a homogeneous population with unary local rules.

    The permutation must fix named entities and preserve types, static facts
    and this initial state. Rules may change several markers on their bound
    member. Every enabled step at one representative therefore has an equally
    labelled step (with permuted bindings) at any other representative.
    """
    if not engine.rules:
        return None
    sorts = next(iter(engine.rules.values()))[0]
    if len(sorts) != 1:
        return None
    sort, = sorts
    members = engine.sort[sort]
    if any(s != sort for s in target[0]):
        return None
    if any(types != sorts for types, _, _ in engine.rels.values()):
        return None
    local = [[1, 0]]
    written = set()
    for binders, guards, effects in engine.rules.values():
        if (binders != sorts or any(g[0] not in (2, 3) or g[2] != local for g in guards)
                or any(e[0] not in (1, 2) or e[2] != local for e in effects)):
            return None
        written.update(effect[1] for effect in effects)
    # Each writable unary fact is one bit. If the entire graph fits the
    # state budget even with all bits independent, keep reference BFS order.
    if len(members) * len(written) < state_budget.bit_length():
        return None

    fixed = set()
    for guard in target[1]:
        if guard[0] in (2, 3):
            terms = guard[2]
        elif guard[0] == 9:
            terms = guard[1:]
        elif guard[0] == COUNT_MEMBERS and guard[1] == sort:
            # A well-typed unary count predicate uses only its local member.
            continue
        else:
            return None
        fixed.update(value for kind, value in terms if kind == 0)
    for ban in forbidden:
        if ban[0] == 3:
            fixed.update(ban[2])
        elif ban[0] != 0:
            return None

    def profiles(facts):
        # Both inputs are in relation order, so tuples have a canonical order.
        by_member = defaultdict(list)
        for relation, (member,) in facts:
            by_member[member].append(relation)
        return {member: tuple(relations) for member, relations in by_member.items()}

    static, initial = profiles(sorted(engine.static)), profiles(start[1])
    classes = {m: (m if m in fixed else None, static.get(m, ()), initial.get(m, ())) for m in members}
    if len(set(classes.values())) == len(members):
        return None

    def key(state):
        # Empty profiles are implicit because each class has a fixed size.
        counts = Counter((classes[m], profile) for m, profile in profiles(state[1]).items())
        return frozenset(counts.items())

    return key
