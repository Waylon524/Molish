"""Explain which author conditions can coincide in one verified NO case."""

from finite03 import cbor
from molish04 import dg


def reachable_members(engine, start, closure, forbid, budget):
    # A valid closure may include unreachable states. Reconstruct BFS depth under
    # the query's interventions, stopping early if every member is reached.
    members = set(closure)
    depths = {start: 0}
    queue = [start]
    checks = 0
    for state in queue:
        if len(depths) == len(members):
            break
        for rule, (sorts, _, _) in sorted(engine.rules.items()):
            for args in engine.domain_bindings(sorts):
                if checks == budget:
                    return depths, checks, False
                checks += 1
                step = engine.step(state, rule, args, forbid)
                if step is None or step[0] in depths:
                    continue
                successor = step[0]
                if successor not in members:
                    raise ValueError("reachable state outside verified closure")
                depths[successor] = depths[state] + 1
                queue.append(successor)
                if len(depths) == len(members):
                    return depths, checks, True
    return depths, checks, True


def closure_conditions(engine, start, closure, forbid, sorts, conditions, parameters, labels, budget):
    # A single author condition (e.g. a default enum state) can lower to multiple
    # wire guards. Keep them together and present the author's declaration order.
    grouped = {}
    for guard, source in conditions:
        grouped.setdefault(source, []).append(guard)
    if len(grouped) < 2:
        return None
    depths, edge_checks, complete = reachable_members(engine, start, closure, forbid, budget)
    patterns = {}
    checks = 0
    for state, depth in depths.items():
        for binding in engine.domain_bindings(sorts):
            if checks == budget:
                complete = False
                break
            checks += 1
            values = tuple(engine.guards(state, guards, binding) for guards in grouped.values())
            if all(values):
                raise ValueError("target satisfied in verified negative closure")
            if values not in patterns:
                example = {"step": depth, "stateDigest": dg(cbor(state)).hex()}
                if parameters:
                    example["binding"] = dict(zip(parameters, (labels[i] for i in binding)))
                patterns[values] = {"values": list(values), "count": 0, "example": example}
            patterns[values]["count"] += 1
        else:
            continue
        break
    return {
        "conditions": list(grouped), "unit": "state-binding" if parameters else "state",
        "complete": complete, "statesReached": len(depths), "transitionChecks": edge_checks,
        "bindingChecks": checks, "patterns": list(patterns.values()),
    }


def print_closure_conditions(case, multiple):
    view = case.get("closureConditions")
    if view is None:
        return
    if multiple:
        print(f"  initial case {case['caseId']}")
    coverage = "complete" if view["complete"] else "partial, counts are lower bounds"
    print(f"    reachable condition combinations ({coverage}, counted by {view['unit']})")
    print("      " + " | ".join(view["conditions"]))
    for row in view["patterns"]:
        truth = " | ".join("true" if value else "false" for value in row["values"])
        sample = row["example"]
        binding = ", ".join(f"{k}={v}" for k, v in sample.get("binding", {}).items())
        print(f"      {truth}  ×{row['count']}  (step {sample['step']}" + (f", {binding}" if binding else "") + ")")
    print("      No reachable state and binding satisfy every condition (verified closure).")
