"""Count distinct projected bindings of a query along a certified biological trace."""

from author_temporal import BoundHistoryEngine, HistoryEngine
from molish04 import dg, replay_witness, verify_query
from solver03 import RuleBindings
from temporal_bindings import HISTORY_OPS, uses_binding


def observable_counts(model, package, engine, report, request, *, budget):
    if isinstance(request, str) or len(request) < 3:
        raise ValueError("--observable expects TRACE PATTERN VARIABLE [VARIABLE ...]")
    trace, pattern, *variables = request
    if trace in report["queries"]:
        witness = report["queries"][trace]
    elif trace in report["invariants"]:
        witness = report["invariants"][trace]["violation"]
    else:
        raise ValueError(f"unknown observable trace {trace}")
    if pattern not in model.queries:
        raise ValueError(f"unknown observable query {pattern}")
    if type(budget) is not int or not 1 <= budget < 2**32:
        raise ValueError("analysis-budget must be a positive 32-bit integer")
    parameters = model.target_parameters[pattern]
    if len(set(variables)) != len(variables) or not set(variables) <= set(parameters):
        raise ValueError(f"expected distinct observable variables from {parameters} for {pattern}")
    if model.queries[pattern][1]:
        raise ValueError("observable pattern must have no intervention; select interventions on the trace")
    columns = [parameters.index(v) for v in variables]
    source = bytes.fromhex(witness["queryCbor"])
    certificate = bytes.fromhex(witness["resultCbor"])
    pattern_query = bytes.fromhex(report["queries"][pattern]["queryCbor"])
    _, _, target, _, _ = verify_query(package, pattern_query)
    sorts, guards = target
    temporal = any(g[0] in HISTORY_OPS for g in guards)
    monitor = (BoundHistoryEngine if uses_binding(target) else HistoryEngine)(engine, target) if temporal else engine
    plan = RuleBindings(monitor, sorts, guards)
    result = {"trace": trace, "pattern": pattern, "variables": variables, "scope": "selected-verified-witnesses",
              "modelDigest": dg(package).hex(), "traceQueryDigest": dg(source).hex(),
              "patternQueryDigest": dg(pattern_query).hex(), "budget": budget, "checks": 0,
              "complete": True, "cases": []}
    ids = [row["caseId"] for row in report["initialCases"]] if "initialCases" in report else [report["caseId"]]
    outcomes = {row["caseId"]: row["verdict"] for row in witness.get("cases", [])}
    if len(ids) == 1 and "cases" not in witness:
        outcomes[ids[0]] = witness["verdict"]
    for cid in ids:
        verdict = outcomes.get(cid, "UNKNOWN")
        case = {"caseId": cid, "verdict": verdict, "steps": []}
        result["cases"].append(case)
        if verdict != "YES":
            case["status"] = "no-witness" if verdict == "NO" else "unknown"
            if verdict == "UNKNOWN":
                result["complete"] = False
            continue
        states, events, _, _ = replay_witness(package, source, certificate, bytes.fromhex(cid))
        case["status"] = "complete"
        if temporal:
            monitored = monitor.initial(states[0])
        for step, state in enumerate(states):
            if temporal:
                if step:
                    rule, binding, _ = events[step - 1]
                    monitored, _ = monitor.step(monitored, rule, binding)
                state = monitored
            matched = set()
            for _, binding in plan.candidates(state):
                if result["checks"] >= budget:
                    case["steps"].append({"step": step, "count": None, "atLeast": len(matched)})
                    case["status"] = "partial"
                    result["complete"] = False
                    break
                result["checks"] += 1
                if monitor.guards(state, guards, binding):
                    matched.add(tuple(binding[column] for column in columns))
            else:
                case["steps"].append({"step": step, "count": len(matched)})
    return result


def observable_lines(result):
    columns = ", ".join(result["variables"])
    yield f"observable {result['trace']} along steps, distinct {columns} matching {result['pattern']}"
    for case in result["cases"]:
        values = [str(row["count"]) if row["count"] is not None else f"UNKNOWN (>={row['atLeast']})"
                  for row in case["steps"]]
        yield f"  initial {case['caseId']}: " + (" -> ".join(values) if values else case["status"])
