"""Inclusion-minimal sets of additional disabled rules for one verified query."""

from itertools import combinations, groupby

from author_compare import covers, restriction_set


def next_subsets(frontier):
    """Join surviving sorted prefixes without materializing a powerset."""
    for _, group in groupby(frontier, key=lambda subset: subset[:-1]):
        for first, second in combinations(group, 2):
            yield first + (second[-1],)


def evaluation(outcome, added):
    """Keep the reusable proof and witness identities once per evaluated subset."""
    row = {k: outcome[k] for k in ("verdict", "stop", "queryCbor", "resultCbor")}
    row.update(added=list(added), disabled=outcome["disabled"], checks=outcome["stats"]["checks"])
    for case in outcome.get("cases", [outcome]):
        view = {k: case[k] for k in ("caseId", "verdict", "stop", "targetBinding") if k in case}
        if case["verdict"] == "YES":
            view["events"] = [{k: event[k] for k in ("rule", "binding")} for event in case["events"]]
        row.setdefault("cases", []).append(view)
    return row


def minimal_blocks(model, target, candidates, solve_subset, *, max_size=None, budget=100_000):
    """Verify the existing query quantifier with each proposed set of additional bans.

    solve_subset(name, disabled, remaining_checks) returns an ordinary checked
    query outcome. Each subset considered costs one unit plus actual solver checks.
    All certificates in this report refer to the original, unmodified model.
    """
    if target not in model.queries:
        raise ValueError(f"unknown minimal-blocks query {target}")
    candidates = list(candidates)
    if not candidates or len(set(candidates)) != len(candidates):
        raise ValueError("--minimal-blocks requires distinct candidate rules")
    for name in candidates:
        if name not in model.rules:
            raise ValueError(f"unknown minimal-blocks candidate rule {name}")
    if type(budget) is not int or not 1 <= budget < 2**32:
        raise ValueError("analysis-budget must be a positive 32-bit integer")
    if max_size is not None and (type(max_size) is not int or not 0 <= max_size < 2**32):
        raise ValueError("block-max-size must be a nonnegative 32-bit integer")

    _, original = model.queries[target]
    old = restriction_set(model, model.forbidden(original))
    redundant = {name for name in candidates if covers(old, restriction_set(model, model.forbidden([name])))}
    active = [name for name in candidates if name not in redundant]
    limit = len(active) if max_size is None else min(max_size, len(active))
    report = {
        "target": target, "quantifier": "each" if model.query_quantifiers[target] else "any",
        "candidates": candidates, "baselineDisabled": list(original),
        "alreadyDisabled": [name for name in candidates if name in redundant],
        "maxSize": limit, "sizeLimited": limit < len(active), "budget": budget,
        "spent": 0, "considered": 0, "checks": 0, "baseline": None,
        "sets": [], "evaluations": [], "complete": False, "stop": "analysis budget",
    }
    tested = {}
    unresolved = False
    frontier = []
    for size in range(limit + 1):
        if size == 0:
            proposals = [()]
        elif size == 1:
            proposals = ((i,) for i in range(len(active)))
        else:
            proposals = next_subsets(frontier)
        surviving = []
        for subset in proposals:
            if report["spent"] >= budget:
                return report
            report["spent"] += 1
            report["considered"] += 1
            parents = [subset[:i] + subset[i + 1:] for i in range(size)]
            # A missing parent was already pruned. Every superset of a proved
            # NO is nonminimal, even when that parent's own minimality is unknown.
            if any(p not in tested or tested[p][1] == "NO" for p in parents):
                continue
            remaining = budget - report["spent"]
            if not remaining:
                return report
            added = [active[i] for i in subset]
            disabled = sorted(set(original).union(added))
            row = evaluation(solve_subset(target, disabled, remaining), added)
            report["checks"] += row["checks"]
            report["spent"] += row["checks"]
            index = len(report["evaluations"])
            verdict = row["verdict"]
            report["evaluations"].append(row)
            tested[subset] = (index, verdict)
            if size == 0:
                report["baseline"] = index
                if verdict != "YES":
                    report["complete"] = verdict == "NO"
                    report["stop"] = "already-unreachable" if verdict == "NO" else "unresolved query"
                    return report
            elif verdict == "NO" and all(tested[p][1] == "YES" for p in parents):
                report["sets"].append({
                    "rules": added, "blocked": index,
                    "restored": [{"rule": rule, "evaluation": tested[p][0]} for rule, p in zip(added, parents)],
                })
            if verdict != "NO":
                surviving.append(subset)
            unresolved |= verdict == "UNKNOWN"
        frontier = surviving
        if not frontier:
            break
    report["complete"] = not unresolved
    report["stop"] = "unresolved query" if unresolved else "complete"
    return report


def format_minimal_blocks(analysis):
    yield (f"minimal blocks {analysis['target']} ({analysis['quantifier']}): {analysis['stop']}, "
           f"size <= {analysis['maxSize']}, {analysis['spent']}/{analysis['budget']} analysis units")
    if analysis["sizeLimited"]:
        yield "  larger sets outside the requested size range"
    for item in analysis["sets"]:
        yield f"  disable {', '.join(item['rules'])} -> NO (evaluation {item['blocked']})"
        for restored in item["restored"]:
            index = restored["evaluation"]
            witnesses = [case for case in analysis["evaluations"][index]["cases"] if case["verdict"] == "YES"]
            example = witnesses[0]
            events = (e["rule"] + (f"({', '.join(e['binding'])})" if e["binding"] else "")
                      for e in example["events"])
            path = " -> ".join(events) or "initial state"
            coverage = f", {len(witnesses)} verified initial cases" if analysis["quantifier"] == "each" else ""
            origin = f", initial {example['caseId'][:12]}" if example.get("caseId") else ""
            yield f"    restore {restored['rule']} -> YES (evaluation {index}{coverage}{origin}): {path}"
