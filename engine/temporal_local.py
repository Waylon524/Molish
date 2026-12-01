"""Certify temporal non-reachability by a forward simulation for each target binding."""

from copy import copy
from math import prod

from finite03 import cbor, head, make_state
from molish04 import check_closure_states
from solver03 import bounded
from temporal_bindings import FILTERED_COUNT, LATEST


def subject_of(base, target):
    """A retained event is a concrete application of a unary rule to the same entity."""
    subject = None
    for guard in target[1]:
        if guard[0] not in (10, 11):
            continue
        selectors = [guard[1]] if guard[0] == 10 else guard[1]
        for selector in selectors:
            for event in selector:
                if event[0] != 3 or len(event[2]) != 1:
                    return None
                sort, = base.rules[event[1]][0]
                pair = sort, event[2][0]
                if subject is not None and subject != pair:
                    return None
                subject = pair
    return subject


def refers_to_hidden(guard, hidden):
    op, *args = guard
    if op in (2, 3, 8):
        terms = args[-1]
    elif op in (4, 5, 6, 9):
        terms = args
    elif op in (0, 1, 7, 10, 11):
        # Fixed slots, containment and counters survive in their entirety.
        # Temporal selectors were independently checked by subject_of.
        return False
    else:
        return True
    return any(kind == 0 and entity in hidden for kind, entity in terms)


def local_slice(base, original, forbid, target, binding):
    from author_temporal import HistoryEngine
    from temporal_bindings import ground_target

    # The simulation for ordinary subsequences does not cover sampling a
    # prestate or overwriting the last event after hiding other molecules.
    if any(guard[0] in (FILTERED_COUNT, LATEST) for guard in target[1]):
        return None
    goal = ground_target(target, binding) if binding else target
    subject = subject_of(base, goal)
    if subject is None:
        return None
    sort, entity = subject
    if binding and (target[0] != [sort] or binding[0] != entity):
        return None
    hidden = base.sort[sort] - {entity}
    if not hidden or any(refers_to_hidden(g, hidden) for g in goal[1]):
        return None

    banned = {entry[1] for entry in forbid if entry[0] == 0}
    for rid, (sorts, guards, effects) in base.rules.items():
        if rid in banned:
            continue
        removed = {i for i, s in enumerate(sorts) if not hidden.isdisjoint(base.sort[s])}
        if any(refers_to_hidden(guard, hidden) for guard in guards):
            return None
        for effect in effects:
            if effect[0] in (1, 2):
                terms = effect[2]
                if any(kind == 0 and value in hidden for kind, value in terms):
                    return None
                # A binding with ANY removed argument must write only erased tuples.
                if not removed.issubset(i for kind, i in terms if kind == 1):
                    return None
            elif removed:
                # An erased event writing a shared slot/counter can enable the subject.
                return None

    # Visible instances still satisfy their positive/negative tuple tests. Removing
    # tuples can only enable an additional vacancy guard or relax a uniqueness key.
    # Static tuples are restricted in the same way; tracks, counters, slots and
    # interventions keep original IDs and semantics. All rules retain their wire IDs.
    projected = copy(base)
    projected.sort = {s: members - hidden for s, members in base.sort.items()}
    projected.static = {(r, args) for r, args in base.static if hidden.isdisjoint(args)}
    projected.__dict__.pop("static_by_relation", None)
    initial = original[0], tuple((r, args) for r, args in original[1] if hidden.isdisjoint(args)), original[2]
    projected.start = [initial]
    return subject, HistoryEngine(projected, goal), goal


def prove_local(engine, start, target, forbid, limits):
    cost = dict(states=0, checks=0, ruleBindingsTested=0, targetBindingsTested=0)
    if len(target[0]) > 1 or any(g[0] in (FILTERED_COUNT, LATEST) for g in target[1]):
        return None, cost
    first = next(engine.domain_bindings(target[0]), None)
    history = [guard for guard in target[1] if guard[0] in (10, 11)]
    if first is None or engine.guards(start, history, first):
        # All histories start at zero. Let ordinary search see initial witnesses first.
        return None, cost
    for guard in history:
        selectors = [guard[1]] if guard[0] == 10 else guard[1]
        if any(record[0] == 0 for selector in selectors for record in selector):
            return None, cost
    original = engine.biological(start)
    structural_checks = 1 + len(engine.rules)
    slice_count = prod(len(engine.sort[s]) for s in target[0])
    case_bytes = len(cbor([original, 6, []])) - 1 + len(head(4, slice_count))
    closures = []
    for binding in engine.domain_bindings(target[0]):
        # An abstract search can enable extra paths. Reserve half of the remaining
        # per-query work for concrete search if the projection is inconclusive.
        checks_left = limits[2] // 2 - cost["checks"]
        states_left = limits[1] // 2 - cost["states"]
        if checks_left <= structural_checks or states_left < 1:
            return None, cost
        cost["checks"] += structural_checks
        entry = local_slice(engine.base, original, forbid, target, binding)
        if entry is None:
            return None, cost
        _, projected, goal = entry
        stats = {}
        # The outer solver charges the actual certificate with its original start.
        budget = [1, states_left, checks_left - structural_checks, 2**32 - 1]
        result = bounded(projected, 0, goal, budget, forbid, stats=stats)
        for key in cost:
            cost[key] += stats[key]
        if result[0] == 0:
            # Removing other objects may have freed a keyed site. Return YES only
            # for a fixed target when its shortest abstract path also replays on
            # the original model. Other existential bindings may have shorter paths.
            if binding:
                return None, cost
            trace = result[3][0][2][0]
            if (len(trace) + 1 > states_left - stats["states"]
                    or len(trace) + 1 > checks_left - structural_checks - stats["checks"]):
                return None, cost
            state = start
            concrete = []
            cost["states"] += 1
            for rule, args, _ in trace:
                cost["checks"] += 1
                cost["ruleBindingsTested"] += 1
                step = engine.step(state, rule, args, forbid)
                if step is None:
                    return None, cost
                state, delta = step
                cost["states"] += 1
                concrete.append([rule, args, delta])
            cost["checks"] += 1
            cost["targetBindingsTested"] += 1
            if (engine.guards(state, target[1], binding)
                    and len(cbor([original, 0, [concrete, list(binding)]])) <= limits[3]):
                return (0, [concrete, list(binding)]), cost
            return None, cost
        if result[0] != 1:
            return None, cost
        closure = result[3][0][2]
        case_bytes += len(cbor(closure))
        if case_bytes > limits[3]:
            return None, cost
        closures.append(closure)
    return ((6, closures) if closures else None), cost


def local_state(raw):
    if (not isinstance(raw, list) or len(raw) != 3 or not all(isinstance(v, list) for v in raw)
            or any(type(v) is not int for v in (*raw[0], *raw[2]))
            or any(not isinstance(fact, list) or len(fact) != 2 or type(fact[0]) is not int
                   or not isinstance(fact[1], list) or any(type(v) is not int for v in fact[1])
                   for fact in raw[1])):
        raise ValueError("LOCAL_STATE")
    return make_state(raw)


def check_local(engine, original, target, forbid, proof, limits):
    if not isinstance(proof, list) or not proof or len(target[0]) > 1:
        raise ValueError("LOCAL_PROOF")
    rows = prod(len(engine.sort[s]) for s in target[0])
    if len(proof) != rows:
        raise ValueError("LOCAL_BINDING_COVERAGE")
    slices = []
    total_states = total_checks = 0
    for binding, closure in zip(engine.domain_bindings(target[0]), proof):
        if not isinstance(closure, list) or not closure:
            raise ValueError("LOCAL_CLOSURE")
        total_states += len(closure)
        if total_states > limits[1]:
            raise ValueError("LOCAL_STATE_BUDGET")
        entry = local_slice(engine.base, original, forbid, target, binding)
        if entry is None:
            raise ValueError("LOCAL_SIMULATION")
        (sort, subject), projected, goal = entry
        tests_per_state = 1 + sum(prod(len(projected.sort[s]) for s in sorts)
                                  for sorts, _, _ in projected.rules.values())
        total_checks += 1 + len(engine.rules) + tests_per_state * len(closure)
        if total_checks > limits[2]:
            raise ValueError("LOCAL_CHECK_BUDGET")
        check_closure_states(projected, projected.start[0], closure, goal, forbid, decode_state=local_state)
        slices.append({"subject": subject, "binding": list(binding), "states": len(closure)})
    return {"subjectSort": sort, "slices": slices, "closureSize": total_states, "checks": total_checks}
