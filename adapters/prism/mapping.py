"""Map a finite MolIR state query to first-hit CTMC transitions with named clocks."""

from collections import deque
from fractions import Fraction

from author import CONTACT, compile_file, reads_occupancy
from finite import cbor
from molir import dg, pack_state_query, verify_query
from temporal_bindings import HISTORY_OPS


class MappingError(ValueError):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code = code
        self.details = details


def build_mapping(model_path, config, *, max_states=1024, max_checks=100000):
    """Use the ordinary Molish initial state, rule bindings, interventions and goal.

    The caller validates the physical units, clock scope and finite nonnegative
    rate values. State zero is initial. Targets and deadlocks are absorbing.
    """
    if any(type(n) is not int or n < 1 for n in (max_states, max_checks)):
        raise ValueError("mapping budgets must be positive integers")
    model, package, engine = compile_file(model_path)
    name, rates = config["query"], config["rates"]
    if name not in model.queries:
        raise MappingError("UNKNOWN_QUERY", f"unknown state query {name}", query=name)
    unknown = sorted(rates.keys() - model.rules.keys())
    if unknown:
        rule = unknown[0]
        raise MappingError("UNKNOWN_RULE", f"rate refers to unknown rule {rule}",
                           parameter=f"rates.{rule}", rule=rule)
    if len(engine.start) != 1:
        raise MappingError("MULTIPLE_INITIAL_STATES", "this adapter needs a single initial state",
                           initialStates=len(engine.start))
    target, disabled = model.queries[name]
    sorts, conditions = target
    if any(guard[0] in HISTORY_OPS for guard in conditions):
        raise MappingError("UNSUPPORTED_QUERY", "event-history queries need a history-aware mapping", query=name)
    if CONTACT not in engine.rels and any(reads_occupancy(g) for g in conditions):
        raise MappingError("UNSUPPORTED_QUERY", "query references undeclared occupancy", query=name)
    forbid = model.forbidden(disabled)
    # Bind the same qualitative query as "molish check" with its default budgets.
    # The separate graph budget below controls only this quantitative calculation.
    query = pack_state_query(dg(package), model.query_quantifiers[name], target, forbid, [1, 1024, 100000, 65536])
    verify_query(package, query)
    labels = {entity: label for label, (entity, _) in model.entities.items()}
    start, = engine.start
    states = {start: 0}
    queue = deque([start])
    transitions, targets = [], []
    checks = 0

    def candidates(domains):
        nonlocal checks
        for binding in engine.domain_bindings(domains):
            if checks >= max_checks:
                raise MappingError("CHECK_LIMIT", "CTMC mapping exceeded its binding-check budget", limit=max_checks)
            checks += 1
            yield binding

    while queue:
        state = queue.popleft()
        source = states[state]
        if any(engine.guards(state, conditions, b) for b in candidates(sorts)):
            targets.append(source)
            continue
        outgoing = {}
        seen_events = set()
        for rid, (domains, _, _) in sorted(engine.rules.items()):
            rule, terms = model.compiled_rules[rid]
            for args in candidates(domains):
                update = engine.step(state, rid, args, forbid)
                if update is None:
                    continue
                binding = engine.args(terms, args)
                event = (rule, binding)
                if event in seen_events:
                    raise MappingError("AMBIGUOUS_BINDING", f"more than one enabled event represents {rule}{binding}",
                                       rule=rule, binding=[labels[e] for e in binding])
                seen_events.add(event)
                end, _ = update
                if end == state:
                    # Memoryless self-events cannot change a state first-hit time.
                    continue
                members = [labels[e] for e in binding]
                if rule not in rates or "value" not in rates[rule]:
                    raise MappingError("MISSING_RATE", f"missing per-binding rate for {rule}({', '.join(members)})",
                                       rule=rule, binding=members, parameter=f"rates.{rule}.value")
                rate = Fraction(str(rates[rule]["value"]))
                if rate < 0:
                    raise MappingError("INVALID_RATE", f"negative rate for {rule}", parameter=f"rates.{rule}.value")
                if not rate:
                    continue
                if end not in states:
                    if len(states) >= max_states:
                        raise MappingError("STATE_LIMIT", "CTMC mapping exceeded its state budget", limit=max_states)
                    states[end] = len(states)
                    queue.append(end)
                dest = states[end]
                if dest not in outgoing:
                    outgoing[dest] = {"rate": Fraction(), "events": []}
                group = outgoing[dest]
                group["rate"] += rate
                group["events"].append({"rule": rule, "binding": members})
        for dest, group in sorted(outgoing.items()):
            transitions.append({"from": source, "to": dest, "rate": str(group["rate"]), "events": group["events"]})

    return {"modelSha256": dg(package).hex(), "querySha256": dg(query).hex(),
            "stateCount": len(states), "stateSha256": [dg(cbor(s)).hex() for s in states],
            "targetStates": targets, "transitions": transitions,
            "stats": {"bindingChecks": checks, "maxStates": max_states, "maxChecks": max_checks}}
