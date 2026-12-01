"""Check each projected target binding across paths, retaining ordinary proof envelopes."""

from dataclasses import replace
from itertools import product
from math import prod

from author import unique
from finite03 import cbor
from molish04 import dg


def specialize_guard(guard, terms):
    def term(value):
        return terms[value[1]] if value[0] == 1 else value

    def event(pattern):
        if pattern[0] == 3:
            return [3, pattern[1], [term(arg) for arg in pattern[2]]]
        return pattern

    op = guard[0]
    if op in (2, 3, 8):
        return [*guard[:-1], [term(arg) for arg in guard[-1]]]
    if op in (4, 5, 6, 9):
        return [op, *(term(arg) for arg in guard[1:])]
    if op == 10:
        return [op, event(guard[1]), *guard[2:]]
    if op == 13:
        pre = unique([specialize_guard(g, terms) for g in guard[2]])
        return [op, event(guard[1]), pre, *guard[3:]]
    if op in (11, 14):
        return [op, [event(pattern) for pattern in guard[1]], *guard[2:]]
    if op == 12:
        from member_count import map_member_terms
        return map_member_terms(guard, term)
    return guard


def reachable_bindings(model, package, engine, request, *, budget, max_checks, max_initials=None, closure_only=False):
    # The same entry point verifies witnesses, negative proofs and all initial cases.
    from molish import check_queries

    if isinstance(request, str) or not request:
        raise ValueError("--reachable-bindings requires a target followed by optional variable names")
    name, *variables = request
    if name not in model.queries and name not in model.invariants:
        raise ValueError(f"unknown reachable-bindings target {name}")
    if not 1 <= budget < 2**32 or not 1 <= max_checks < 2**32:
        raise ValueError("analysis-budget and max-checks must be positive 32-bit integers")
    parameters = model.target_parameters[name]
    variables = variables or parameters.copy()
    if len(set(variables)) != len(variables) or not set(variables) <= set(parameters):
        raise ValueError(f"expected distinct query variables from {parameters} for {name}")
    target, disabled = model.queries[name] if name in model.queries else (model.invariants[name], [])
    sorts, _ = target
    indices = [parameters.index(v) for v in variables]
    remaining = [i for i in range(len(sorts)) if i not in indices]
    residual = [parameters[i] for i in remaining]
    domains = [sorted(engine.sort[sorts[i]]) for i in indices]
    total = prod(map(len, domains))
    labels = {i: label for label, (i, _) in model.entities.items()}
    initials = [dg(cbor(start)).hex() for start in engine.start]
    rows = []
    unresolved = solver_checks = query_bytes = result_bytes = 0
    for values in product(*domains):
        available = budget - len(rows) - solver_checks
        if available <= 1:
            break
        terms = dict(zip(indices, ([0, value] for value in values)))
        terms.update((i, [1, j]) for j, i in enumerate(remaining))
        conditions = [(specialize_guard(g, terms), text) for g, text in model.query_conditions[name]]
        fixed_target = [[sorts[i] for i in remaining], unique([g for g, _ in conditions])]
        one = replace(model, queries={name: (fixed_target, disabled)}, invariants={}, expectations={}, scoped_expectations=[],
                      query_conditions={name: conditions}, target_parameters={name: residual})
        output = check_queries(one, package, engine, max_checks=min(max_checks, available - 1),
                               all_initials=True, max_initials=max_initials, closure_only=closure_only)["queries"][name]
        solver_checks += output["stats"]["checks"]
        query_bytes += len(output["queryCbor"]) // 2
        result_bytes += len(output["resultCbor"]) // 2
        binding = dict(zip(variables, (labels[v] for v in values)))
        cases = []
        for case in output["cases"]:
            result = {k: case[k] for k in ("caseId", "verdict", "usage")}
            if case["verdict"] == "YES":
                result["witnessBinding"] = binding | case.get("targetBinding", {})
                result["events"] = [{k: event[k] for k in ("rule", "binding")} for event in case["events"]]
            elif case["verdict"] == "UNKNOWN":
                result["stop"] = case["stop"]
                unresolved += 1
            cases.append(result)
        rows.append({"binding": binding, "cases": cases,
                     "queryCbor": output["queryCbor"], "resultCbor": output["resultCbor"]})
    untested = total - len(rows)
    unresolved += untested * len(initials)
    return {"target": name, "targetKind": "query" if name in model.queries else "invariantViolation",
            "variables": variables, "domains": {v: [labels[i] for i in domain] for v, domain in zip(variables, domains)},
            "initialCases": initials, "totalBindings": total, "untestedBindings": untested,
            "unknownCases": unresolved, "complete": unresolved == 0, "budget": budget,
            "checks": len(rows) + solver_checks, "queryBytes": query_bytes, "resultBytes": result_bytes, "rows": rows}


def print_reachable_bindings(report):
    state = "complete" if report["complete"] else "partial"
    print(f"reachable bindings {report['target']} ({report['targetKind']}, {state}, "
          f"{report['checks']}/{report['budget']} checks)")
    numbers = {case_id: n for n, case_id in enumerate(report["initialCases"], 1)}
    for row in report["rows"]:
        binding = ", ".join(f"{k}={v}" for k, v in row["binding"].items()) or "(no variables)"
        outcomes = ", ".join(f"#{numbers[c['caseId']]} {c['verdict']}" for c in row["cases"])
        print(f"  {binding}: {outcomes}")
    if report["untestedBindings"]:
        print(f"  {report['untestedBindings']} untested bindings: UNKNOWN for every initial case (analysis budget)")
