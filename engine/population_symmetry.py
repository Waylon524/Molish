"""Quotient by indistinguishable unary members under finite global control.

Every permutation within a class preserves each rule, target and intervention.
A second partition by the current local profile is the stabilizer of a state,
so one binding per nonempty profile suffices for single-binder transitions.
"""

from collections import defaultdict, deque

from finite import cbor
from member_count import OP, LOCAL, validate_member_count
from unwritten import writer_restrictions


def _require(ok, why):
    if not ok:
        raise ValueError("POPULATION_" + why)


def _profiles(facts):
    result = defaultdict(list)
    for rid, (member,) in facts:
        result[member].append(rid)
    return {k: tuple(v) for k, v in result.items()}


def _partition(engine, start, target, forbid):
    # Slot/counter indices are global coordinates, never member-indexed here.
    if not engine.rels or engine.parents:
        return None
    sorts = next(iter(engine.rels.values()))[0]
    if len(sorts) != 1 or any(types != sorts for types, _, _ in engine.rels.values()):
        return None
    sort = sorts[0]
    members = engine.sort[sort]
    if len(members) < 2:
        return None
    signature = defaultdict(set)
    fixed = set()
    for ban in forbid:
        if ban[0] == 3:
            fixed.update(ban[2])
        elif ban[0] not in (0, 1):
            return None
    # Equal incidence in a conjunction permits the expanded all-is pattern,
    # while a single named occurrence retains that individual's identity.
    def read(group, binders, guards, effects):
        if binders and binders != [sort]:
            return False
        for effect, rows in ((False, guards), (True, effects)):
            for row in rows:
                op = row[0]
                if op == 0 or op == (3 if effect else 7):
                    continue
                if not effect and op == OP:
                    validate_member_count(engine, binders, row)
                    if row[1] != sort or any(a[2] != [LOCAL] for a in row[2]):
                        return False
                    continue
                if not effect and op == 9:
                    fixed.update(i for kind, i in row[1:] if kind == 0)
                    continue
                if op not in ((1, 2) if effect else (2, 3)):
                    return False
                if row[1] not in engine.rels or len(row[2]) != 1:
                    return False
                kind, member = row[2][0]
                if kind == 0 and member in members:
                    signature[member].add((group, effect, op, row[1]))
                elif kind != 1 or not binders or member != 0:
                    return False
        return True

    if not read(None, *target, []):
        return None
    for rid, (binders, guards, effects) in engine.rules.items():
        if not read(rid, binders, guards, effects):
            return None
    static = _profiles(sorted(engine.static))
    initial = _profiles(start[1])
    groups = defaultdict(list)
    for member in sorted(members):
        key = (member if member in fixed else None, frozenset(signature[member]),
               static.get(member), initial.get(member))
        groups[key].append(member)
    if len(groups) == len(members):
        return None
    return sort, list(groups.values())


def _encode(classes, state):
    marks = _profiles(state[1])
    histograms, representatives = [], []
    for group in classes:
        profiles = defaultdict(list)
        for member in group:
            profiles[marks.get(member, ())].append(member)
        histograms.append(tuple((profile, len(ids)) for profile, ids in sorted(profiles.items())))
        representatives.extend(ids[0] for ids in profiles.values())
    return (state[0], state[2], tuple(histograms)), sorted(representatives)


def _decode(engine, classes, row):
    slots, counts, histograms = row
    _require(len(histograms) == len(classes), "CLASSES")
    facts = []
    for group, histogram in zip(classes, histograms):
        offset = 0
        previous = None
        for profile, n in histogram:
            _require(type(n) is int and 0 < n <= len(group) - offset, "MULTIPLICITY")
            _require(isinstance(profile, (list, tuple)) and all(type(r) is int and r in engine.rels
                     and engine.rels[r][1] == 1 for r in profile), "MARKER")
            _require(tuple(profile) == tuple(sorted(set(profile))) and
                     (previous is None or tuple(profile) > previous), "ORDER")
            previous = tuple(profile)
            facts.extend((r, (member,)) for member in group[offset:offset + n] for r in profile)
            offset += n
        _require(offset == len(group), "COVERAGE")
    state = (tuple(slots), tuple(sorted(facts)), tuple(counts))
    _require(engine.valid(state), "STATE")
    return state


def _bindings(sorts, representatives):
    return ([m] for m in representatives) if sorts else ([],)


def population_cost(engine, target, proof):
    """Count all representative bindings before expanding any submitted state."""
    _require(isinstance(proof, list) and proof, "EMPTY")
    binders = [target[0], *(r[0] for r in engine.rules.values())]
    local = sum(bool(b) for b in binders)
    fixed = len(binders) - local
    cost = 0
    for row in proof:
        _require(isinstance(row, (tuple, list)) and len(row) == 3 and
                 all(isinstance(column, (tuple, list)) for column in row), "ROW")
        cost += fixed + local * sum(len(hist) for hist in row[2])
    return len(proof), cost


def check_population(engine, start, target, forbid, proof, limits):
    """Check a closed, target-free set of orbits, without invoking the search."""
    _require(start in engine.start, "INITIAL")
    writer_restrictions(engine, forbid)
    states, checks = population_cost(engine, target, proof)
    _require(limits[0] > 0 and states <= limits[1] and checks <= limits[2] and
             len(cbor([start, 12, proof])) <= limits[3], "BUDGET")
    partition = _partition(engine, start, target, forbid)
    _require(partition is not None, "UNSUPPORTED")
    sort, classes = partition
    keys = set()
    for row in proof:
        origin = _decode(engine, classes, row)
        key, _ = _encode(classes, origin)
        _require(not keys or previous < key, "DUPLICATE_OR_UNSORTED")
        previous = key
        keys.add(key)
    _require(_encode(classes, start)[0] in keys, "START")
    for row in proof:
        state = _decode(engine, classes, row)
        _, representatives = _encode(classes, state)
        for binding in _bindings(target[0], representatives):
            _require(not engine.guards(state, target[1], binding), "TARGET")
        for rid, (binders, _, _) in engine.rules.items():
            for binding in _bindings(binders, representatives):
                step = engine.step(state, rid, binding, forbid)
                if step is not None:
                    _require(_encode(classes, step[0])[0] in keys, "EDGE")
    return {"kind": "orbit-closure", "states": states, "checks": checks, "sortId": sort,
            "populationSize": len(engine.sort[sort]), "classes": len(classes)}


def population_case(engine, start, target, forbid, remaining, *, usage=None):
    """Attempt quotient BFS only on populations with global control or aggregate guards."""
    if not engine.rules or not engine.rels:
        return None
    # Purely local populations already have a cheaper per-member strategy.
    if not (engine.slots or engine.count or any(not b or any(g[0] == OP for g in gs)
                                                for b, gs, _ in engine.rules.values())):
        return None
    partition = _partition(engine, start, target, forbid)
    if partition is None:
        return None
    sort, classes = partition
    if len(engine.sort[sort]) < 8 or remaining[1] < 1:
        return None
    first = _encode(classes, start)
    parents = {first[0]: None}
    queue = deque([(start, *first)])
    checks = goals = 0
    while queue:
        state, key, representatives = queue.popleft()
        for binding in _bindings(target[0], representatives):
            goals += 1
            checks += 1
            if checks > remaining[2]:
                return None
            if engine.guards(state, target[1], binding):
                events = []
                while parents[key] is not None:
                    key, step = parents[key]
                    events.append(step)
                proof = [events[::-1], binding]
                if len(cbor([start, 0, proof])) > remaining[3]:
                    return None
                if usage is not None:
                    usage.update(goals=goals, rules=checks - goals)
                return 0, proof, len(parents), checks
        for rid, (binders, _, _) in sorted(engine.rules.items()):
            for binding in _bindings(binders, representatives):
                checks += 1
                if checks > remaining[2]:
                    return None
                step = engine.step(state, rid, binding, forbid)
                if step is None:
                    continue
                successor, delta = step
                next_key, members = _encode(classes, successor)
                if next_key in parents:
                    continue
                if len(parents) >= remaining[1]:
                    return None
                parents[next_key] = key, [rid, binding, delta]
                queue.append((successor, next_key, members))
    proof = sorted(parents)
    if len(cbor([start, 12, proof])) <= remaining[3]:
        if usage is not None:
            usage.update(goals=goals, rules=checks - goals)
        return 12, proof, len(proof), checks
    return None
