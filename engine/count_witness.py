"""Construct shortest witnesses for simple counts, leaving other goals to the search."""

from collections import deque

from bipartite import matching_cover
from member_count import LOCAL


class ProbeLimit(Exception):
    pass


def local_rules(engine, sort):
    for binders, guards, effects in engine.rules.values():
        if (binders != [sort]
                or any(g[0] not in (2, 3) or g[2] != [[1, 0]] for g in guards)
                or any(e[0] not in (1, 2) or e[2] != [[1, 0]] or [] in engine.rels[e[1]][2]
                       for e in effects)):
            return False
    return True


def member_paths(start, members, marker, needed, rules, step, admit):
    # Interleave the independent local BFS frontiers. The first k members
    # reached minimize the sum of individual distances, including under bans.
    queue = deque((member, start) for member in members)
    parents = {}
    finished = set()
    events = []
    while queue:
        member, state = queue.popleft()
        if member in finished:
            continue
        for rule in rules:
            update = step(state, rule, [member])
            if update is None:
                continue
            end, _ = update
            if end == start or (member, end) in parents:
                continue
            admit(end)
            parents[member, end] = state, rule
            if (marker, (member,)) not in end[1]:
                queue.append((member, end))
                continue
            path = []
            while end != start:
                end, previous_rule = parents[member, end]
                path.append((previous_rule, [member]))
            events.extend(reversed(path))
            finished.add(member)
            if len(finished) == needed:
                return events
            break
    return None


def paired_paths(engine, start, marked, marker, needed, plans, step, limit):
    # If any transition could newly mark two members, k direct additions
    # would cease to be a lower bound on the shortest witness.
    writers = []
    for rid, plan in plans:
        sorts, _, effects = engine.rules[rid]
        terms = {tuple(e[2][0]) for e in effects if e[0] == 1 and e[1] == marker}
        if len(terms) > 1:
            return
        if len(sorts) == 2 and terms and min(map(len, plan.domains)) >= needed:
            kind, index = next(iter(terms))
            if kind == 1:
                writers.append((rid, plan, index))
    for rid, plan, index in writers:
        def edges():
            for _, args in plan.candidates(start):
                if args[index] not in marked and step(start, rid, args) is not None:
                    yield args[index], args[1-index]
        found = matching_cover(edges(), limit=limit)
        if found and len(found[0]) >= needed:
            return [(rid, [r, m] if index else [m, r]) for m, r in sorted(found[0].items())[:needed]]
    return None


def count_witness(engine, start, guard, minimum, forbid, plans, states_left, checks_left):
    """Return a proposed ordinary event list and the actual probe charges, even on failure."""
    _, sort, atoms, _, _ = guard
    if len(atoms) != 1 or atoms[0][0] != 2 or atoms[0][2] != [LOCAL]:
        return None, 0, 0
    marker = atoms[0][1]
    if engine.rels[marker][1] != 1:
        return None, 0, 0
    members = engine.sort[sort]
    marked = {args[0] for relation, args in start[1] if relation == marker and args[0] in members}
    needed = minimum - len(marked)
    # Reserve at least half of both remaining budgets for ordinary search.
    state_limit, check_limit = states_left // 2, checks_left // 2
    if not 0 < needed <= min(state_limit, check_limit, len(members) - len(marked)):
        return None, 0, 0
    states = {start}
    tested = 0

    def step(state, rule, args):
        nonlocal tested
        if tested >= check_limit:
            raise ProbeLimit
        tested += 1
        return engine.step(state, rule, args, forbid)

    def admit(state):
        if state not in states:
            if len(states) - 1 >= state_limit:
                raise ProbeLimit
            states.add(state)

    path = None
    try:
        if local_rules(engine, sort):
            # One-step independent populations already have a direct orbit search.
            if all(any(e[0] == 1 and e[1] == marker for e in effects)
                   for _, _, effects in engine.rules.values()):
                return None, 0, 0
            actions = member_paths(start, sorted(members - marked), marker, needed,
                                   sorted(engine.rules), step, admit)
        else:
            actions = paired_paths(engine, start, marked, marker, needed, plans, step, check_limit)
        if actions:
            state, events = start, []
            for rule, args in actions:
                update = step(state, rule, args)
                if update is None:
                    break
                state, delta = update
                admit(state)
                events.append([rule, list(args), delta])
            else:
                path = state, events
    except ProbeLimit:
        pass
    return path, len(states) - 1, tested
