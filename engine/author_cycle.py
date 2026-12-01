"""Direction-preserving comparisons of finite words extracted from checked witnesses."""


from math import lcm


def _align(left, right, length, anchor, budget):
    n, m = len(left), len(right)
    k = n if length is None else length
    if anchor and (anchor[0] > n or anchor[1] > m):
        raise ValueError("cycle anchor outside the selected word")
    result = {"status": "NO", "complete": True, "checks": 0, "matches": []}
    if length is None and n != m:
        result["reason"] = "different-cycle-lengths"
        return result
    # Once both cyclic indices recur together the rest is an exact repetition.
    comparisons = min(k, lcm(n, m))

    # In equal-length cycles the origin pair (i, i + offset) represents a
    # single relative phase. For a full revolution one origin is sufficient.
    # For shorter windows a match can start anywhere at that relative phase.
    if anchor:
        groups = [[(anchor[0] - 1, anchor[1] - 1)]]
    elif n == m:
        origins = range(1 if k >= n else n)
        groups = (((i, (i + offset) % n) for i in origins) for offset in range(n))
    else:
        # Unequal periods have no single offset modulo a common word length.
        groups = ([(i, j)] for i in range(n) for j in range(m))

    for candidates in groups:
        for i, j in candidates:
            for t in range(comparisons):
                if result["checks"] >= budget:
                    result.update(complete=False, reason="budget",
                                  status="YES" if result["matches"] else "UNKNOWN")
                    return result
                result["checks"] += 1
                if left[(i + t) % n] != right[(j + t) % m]:
                    break
            else:
                match = {"leftStart": i + 1, "rightStart": j + 1, "length": k}
                if n == m:
                    match["offset"] = (j - i) % n
                result["matches"].append(match)
                result["status"] = "YES"
                break
    return result


def _checked_word(row, bindings):
    if row.get("verdict") != "YES":
        return [], "no-witness" if row.get("verdict") == "NO" else "unresolved-query"
    if bindings:
        return [row["targetBinding"][key] for key in bindings], None
    events, frames = row["events"], row["frames"]
    if not events:
        return [], "empty-trace"
    if frames[0] != frames[-1]:
        return [], "open-trace"
    return [{"rule": event["rule"], "binding": event["binding"]} for event in events], None


def align_cycles(model, report, left, right, *, bindings=(), anchor=None, length=None, budget=100_000):
    """Read one positive witness per query and initial case, keeping its original order.

    Event words require a return to the initial biological state. Binding words use
    the caller's declared cyclic order of same-sort query parameters. All coordinates
    are one-based except for the relative offset, which is zero-based.
    """
    if type(budget) is not int or budget < 0:
        raise ValueError("cycle budget must be a nonnegative integer")
    if length is not None and (type(length) is not int or length < 1):
        raise ValueError("cycle length must be a positive integer")
    if anchor is not None and (len(anchor) != 2 or any(type(i) is not int or i < 1 for i in anchor)):
        raise ValueError("cycle anchor requires two positive one-based positions")
    if isinstance(bindings, str) or len(set(bindings)) != len(bindings):
        raise ValueError("cycle bindings must name distinct query parameters in cyclic order")
    sorts = set()
    case_ids = ([row["caseId"] for row in report["initialCases"]] if "initialCases" in report
                else [report["caseId"]])
    sources = []
    for name in (left, right):
        if name not in model.queries or name not in report["queries"]:
            raise ValueError(f"unknown cycle query {name}")
        parameter_sorts = dict(zip(model.target_parameters[name], model.queries[name][0][0]))
        for variable in bindings:
            if variable not in parameter_sorts:
                raise ValueError(f"unknown cycle binding {variable} in {name}")
            sorts.add(parameter_sorts[variable])
        outcome = report["queries"][name]
        if "cases" in outcome:
            sources.append({row["caseId"]: row for row in outcome["cases"]})
        elif len(case_ids) == 1:
            sources.append({case_ids[0]: outcome})
        else:
            raise ValueError("cycle alignment needs per-initial-case query results")
    if len(sorts) > 1:
        raise ValueError("cycle bindings must share a declared type across both queries")

    result = {"modelDigest": report["modelDigest"], "queries": [left, right],
              "scope": "selected-verified-witnesses", "direction": "preserved",
              "quantifier": "any-same-initial-pair", "mode": "bindings" if bindings else "events",
              "cases": [], "budget": budget, "checks": 0}
    if bindings:
        result["bindings"] = list(bindings)
    if anchor:
        result["anchor"] = list(anchor)
    if length is not None:
        result["length"] = length
    for case_id in case_ids:
        rows = [source.get(case_id, {}) for source in sources]
        (lhs, lerr), (rhs, rerr) = [_checked_word(row, bindings) for row in rows]
        case = {"caseId": case_id, "sourceVerdicts": [row.get("verdict", "UNKNOWN") for row in rows]}
        if lerr or rerr:
            case.update(status="UNKNOWN", complete=False, reasons=[lerr, rerr])
        else:
            compared = _align(lhs, rhs, length, anchor, budget - result["checks"])
            case.update(compared, wordLengths=[len(lhs), len(rhs)])
            result["checks"] += compared["checks"]
        result["cases"].append(case)
    statuses = {case["status"] for case in result["cases"]}
    result["complete"] = all(case["complete"] for case in result["cases"])
    result["status"] = "YES" if "YES" in statuses else "NO" if statuses == {"NO"} else "UNKNOWN"
    return result


def cycle_lines(result):
    left, right = result["queries"]
    yield f"align-cycle {left} / {right}: {result['status']} (selected verified witnesses)"
    for case in result["cases"]:
        matches = [f"{m['leftStart']}~{m['rightStart']} for {m['length']}" for m in case.get("matches", [])]
        reasons = [reason for reason in case.get("reasons", []) if reason]
        if case.get("reason"):
            reasons.append(case["reason"])
        details = ", ".join(matches + reasons)
        yield f"  initial {case['caseId']}: {case['status']}" + (f" ({details})" if details else "")
