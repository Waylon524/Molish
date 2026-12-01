"""Inclusion-minimal sufficient rule sets for one initial state and one target binding."""

from dataclasses import replace
from itertools import product
from math import prod

from author import unique
from author_compare import covers, restriction_set
from author_minimal_blocks import evaluation, next_subsets
from author_reachable_bindings import specialize_guard
from finite03 import cbor
from molish04 import dg


def minimal_supports(model, package, engine, request, *, budget, max_checks, max_initials=None, closure_only=False):
    from molish import check_queries

    if isinstance(request, str) or len(request) < 2:
        raise ValueError("--minimal-supports requires a query and at least one candidate rule")
    name, *candidates = request
    if name not in model.queries:
        raise ValueError(f"unknown minimal-supports query {name}")
    if len(set(candidates)) != len(candidates) or any(r not in model.rules for r in candidates):
        raise ValueError("--minimal-supports requires distinct declared rule names")
    if any(type(n) is not int or not 1 <= n < 2**32 for n in (budget, max_checks)):
        raise ValueError("analysis-budget and max-checks must be positive 32-bit integers")

    (sorts, _), baseline = model.queries[name]
    restrictions = restriction_set(model, model.forbidden(baseline))
    already = [r for r in candidates if covers(restrictions, restriction_set(model, model.forbidden([r])))]
    active = [r for r in candidates if r not in already]
    case_ids = [dg(cbor(state)).hex() for state in engine.start]
    domains = [sorted(engine.sort[s]) for s in sorts]
    labels = {i: n for n, (i, _) in model.entities.items()}
    report = {"target": name, "modelDigest": dg(package).hex(), "scope": "per-initial-and-target-binding",
              "initialCases": case_ids, "candidates": candidates, "alreadyDisabled": already,
              "baselineDisabled": list(baseline), "backgroundRules": [r for r in model.rules if r not in candidates],
              "totalBindings": prod(map(len, domains)), "bindingsStarted": 0, "budget": budget,
              "spent": 0, "considered": 0, "solverChecks": 0, "evaluations": [], "sets": [],
              "complete": False, "stop": "analysis budget"}
    unresolved = False
    for values in product(*domains):
        if report["spent"] >= budget:
            return report
        report["bindingsStarted"] += 1
        binding = dict(zip(model.target_parameters[name], (labels[v] for v in values)))
        terms = {i: [0, v] for i, v in enumerate(values)}
        conditions = [(specialize_guard(g, terms), text) for g, text in model.query_conditions[name]]
        target = [[], unique([g for g, _ in conditions])]
        template = replace(model, invariants={}, expectations={}, scoped_expectations=[],
                           target_parameters={name: []}, query_conditions={name: conditions})
        tested = {}
        frontier = []
        for size in range(len(active) + 1):
            if size == 0:
                subsets = [()]
            elif size == 1:
                subsets = ((i,) for i in range(len(active)))
            else:
                subsets = next_subsets(frontier)
            surviving = []
            for subset in subsets:
                if report["spent"] >= budget:
                    return report
                report["spent"] += 1
                report["considered"] += 1
                parents = [subset[:i] + subset[i+1:] for i in range(size)]
                # A missing parent was already pruned for every initial case.
                if any(p not in tested for p in parents):
                    continue
                if parents and all(any(tested[p][1][cid] == "YES" for p in parents) for cid in case_ids):
                    continue
                remaining = budget - report["spent"]
                if remaining == 0:
                    return report
                kept = [active[i] for i in subset]
                removed = [r for r in active if r not in kept]
                disabled = sorted(set(baseline).union(removed))
                trial = replace(template, queries={name: (target, disabled)})
                result = check_queries(trial, package, engine, min(remaining, max_checks), all_initials=True,
                                       max_initials=max_initials, closure_only=closure_only)["queries"][name]
                row = evaluation(result, removed)
                row["disabledCandidates"] = row.pop("added")
                row.update(binding=binding, retained=kept)
                verdicts = {case["caseId"]: case["verdict"] for case in row["cases"]}
                index = len(report["evaluations"])
                report["evaluations"].append(row)
                report["spent"] += row["checks"]
                report["solverChecks"] += row["checks"]
                tested[subset] = (index, verdicts)
                for cid, verdict in verdicts.items():
                    if verdict == "YES" and all(tested[p][1][cid] == "NO" for p in parents):
                        report["sets"].append({"caseId": cid, "binding": binding, "rules": kept, "sufficient": index,
                            "withoutMember": [{"rule": r, "evaluation": tested[p][0]} for r, p in zip(kept, parents)]})
                unresolved |= "UNKNOWN" in verdicts.values()
                if any(verdict != "YES" for verdict in verdicts.values()):
                    surviving.append(subset)
            frontier = surviving
            if not frontier:
                break
    report.update(complete=not unresolved, stop="unresolved query" if unresolved else "complete")
    return report


def support_lines(report):
    yield f"minimal supports {report['target']}: {report['stop']} ({report['spent']}/{report['budget']} units)"
    for item in report["sets"]:
        variables = ", ".join(f"{k}={v}" for k, v in item["binding"].items())
        rules = ", ".join(item["rules"]) or "(background alone)"
        yield f"  {item['caseId'][:12]} {variables}  retain {rules}  [evaluation {item['sufficient']}]"
