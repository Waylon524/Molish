"""Compare two verified query results in the same check report."""

from collections import defaultdict
from math import prod


def restriction_set(model, records):
    """Canonical bans on state entries, whole compiled rules, or ground instances."""
    result = set()
    instances = defaultdict(set)
    for op, symbol, *operand in records:
        if op == 3:
            instances[symbol].add(tuple(operand[0]))
        else:
            result.add((op, symbol, *operand))
    sizes = {group_id: len(members) for group_id, _, members in model.groups.values()}
    for rule, bindings in instances.items():
        if (0, rule) in result:
            continue
        name, terms = model.compiled_rules[rule]
        sorts = model.rules[name][0][2]
        # Track specialization can replace some author parameters with constants.
        count = prod(sizes[sort] for sort, (variable, _) in zip(sorts, terms) if variable)
        if len(bindings) == count:
            result.add((0, rule))
        else:
            result.update((3, rule, binding) for binding in bindings)
    return result


def covers(outer, inner):
    return all(ban in outer or (ban[0] == 3 and (0, ban[1]) in outer) for ban in inner)


def _initial_factors(frame):
    """Represent each enum, count, occupied actor, and ground relation fact separately."""
    factors = {(kind, name): value for kind in ("states", "counts", "contacts")
               for name, value in frame.get(kind, {}).items()}
    for relation, tuples in frame.get("relations", {}).items():
        for args in tuples:
            factors["relations", f"{relation}({', '.join(args)})"] = True
    return factors


def _reachability_summary(cases, initials, scope, case_ids):
    ids = {row["caseId"] for row in cases}
    selected = ids if case_ids is None else set(case_ids)
    if not selected or not selected <= ids:
        raise ValueError("comparison scope must match existing initial cases")
    different = {}
    same = {}
    for row in cases:
        cid = row["caseId"]
        if cid in selected:
            if row["outcome"] == "blocked":
                different[cid] = row
            elif row["outcome"] != "undetermined":
                same[cid] = row
    unknown = len(selected) - len(different) - len(same)
    details = []
    summary = {"total": len(selected), "excluded": len(ids - selected), "different": len(different),
               "same": len(same), "unknown": unknown, "complete": unknown == 0, "discriminatingCases": details}
    if scope is not None:
        summary["whenInitial"] = scope
    if not different:
        return summary

    # Include every varying biological input. A changing relation may change
    # several ground facts, so collapsing a whole relation into one factor
    # would create spurious single-factor controls.
    factors = {row["caseId"]: _initial_factors(row["frame"]) for row in initials}
    keys = sorted(set().union(*(row.keys() for row in factors.values())))
    varying = [key for key in keys if len({row.get(key) for row in factors.values()}) > 1]
    starts = {cid: tuple(row.get(key, False if key[0] == "relations" else None) for key in varying)
              for cid, row in factors.items() if cid in selected}
    by_id = {}
    for cid, row in different.items():
        context = {}
        for (kind, name), value in zip(varying, starts[cid]):
            context.setdefault(kind, {})[name] = value
        detail = {"caseId": cid, "verdicts": row["verdicts"], "context": context, "controls": []}
        details.append(detail)
        by_id[cid] = detail

    # Index controls by all other factors. Save one actual verified control per
    # factor, in declared report order, even if several alternative values fit.
    for i, (kind, name) in enumerate(varying):
        controls = {}
        for cid in same:
            values = starts[cid]
            controls.setdefault(values[:i] + values[i + 1:], cid)
        for cid, detail in by_id.items():
            values = starts[cid]
            matched = controls.get(values[:i] + values[i + 1:])
            if matched is not None and starts[matched][i] != values[i]:
                detail["controls"].append({"caseId": matched, "kind": kind, "factor": name,
                                           "value": starts[matched][i], "verdicts": same[matched]["verdicts"]})
    return summary


def _context_label(kind, name, value):
    if kind == "contacts":
        return f"bound({name})={value if value is not None else 'none'}"
    if kind == "relations":
        return name if value else f"not {name}"
    return f"{name}={value}"


def comparison_summary_lines(comparison):
    """Yields reachability counts and cases whose verified verdicts differ."""
    summary = comparison["summary"]
    total, different = summary["total"], summary["different"]
    scope = f" when initial {summary['whenInitial']}" if "whenInitial" in summary else ""
    coverage = "complete" if summary["complete"] else "partial"
    yield (f"  reachability{scope}: {different}/{total} confirmed different, {summary['same']} same, "
           f"{summary['unknown']} unknown ({coverage}; {summary['excluded']} outside scope)")
    for case in summary["discriminatingCases"]:
        facts = [_context_label(kind, name, value) for kind, table in case["context"].items()
                 for name, value in table.items()]
        where = ", ".join(facts) if facts else "sole initial context"
        yield f"    {where}: {' → '.join(case['verdicts'])} (case {case['caseId']})"
        for control in case["controls"]:
            changed = _context_label(control["kind"], control["factor"], control["value"])
            yield f"      change only {changed}: {' → '.join(control['verdicts'])} (case {control['caseId']})"


def compare_queries(model, report, baseline, intervention, *, scope=None, case_ids=None):
    """Summarize the existing verifications. Case IDs refer to rows of the two named queries."""
    for name in (baseline, intervention):
        if name not in model.queries:
            raise ValueError(f"unknown comparison query {name}")
    goal, original = model.queries[baseline]
    other_goal, restricted = model.queries[intervention]
    if goal != other_goal:
        raise ValueError(f"{baseline} and {intervention}: comparison requires the same target and parameter sorts")
    quantifier = model.query_quantifiers[baseline]
    if quantifier != model.query_quantifiers[intervention]:
        raise ValueError(f"{baseline} and {intervention}: comparison requires the same initial quantifier")

    old = restriction_set(model, model.forbidden(original))
    new = restriction_set(model, model.forbidden(restricted))
    if not covers(new, old):
        raise ValueError(f"{intervention}: intervention removes a baseline restriction")
    if covers(old, new):
        raise ValueError(f"{intervention}: intervention must add a restriction")
    added = []
    for label in restricted:
        bans = restriction_set(model, model.forbidden([label]))
        if not covers(old, bans):
            added.append(label)
            old.update(bans)

    left, right = (report["queries"][name] for name in (baseline, intervention))
    if "initialCases" in report:
        initials = report["initialCases"]
        ids = [item["caseId"] for item in initials]
        pairs = [{case["caseId"]: case for case in outcome["cases"]} for outcome in (left, right)]
    else:
        ids = [report["caseId"]]
        initials = [{"caseId": ids[0], "frame": left["frames"][0]}]
        pairs = [{ids[0]: outcome} for outcome in (left, right)]
    cases = []
    for case_id in ids:
        before, after = (rows.get(case_id, {}) for rows in pairs)
        verdicts = [row.get("verdict", "UNKNOWN") for row in (before, after)]
        if "UNKNOWN" in verdicts:
            outcome = "undetermined"
        elif verdicts == ["NO", "YES"]:
            raise ValueError("inconsistent case verdicts under a stronger intervention")
        elif verdicts[0] == "NO":
            outcome = "already-unreachable"
        else:
            outcome = "blocked" if verdicts[1] == "NO" else "remains-reachable"
        case = {"caseId": case_id, "verdicts": verdicts, "outcome": outcome}
        bindings = [row.get("targetBinding") for row in (before, after)]
        if any(binding is not None for binding in bindings):
            case["bindings"] = bindings
            if all(binding is not None for binding in bindings):
                # The same compiled target can have different author parameter names.
                values = [tuple(binding[p] for p in model.target_parameters[name])
                          for name, binding in zip((baseline, intervention), bindings)]
                case["sameBinding"] = values[0] == values[1]
        cases.append(case)
    return {"baseline": baseline, "intervention": intervention, "added": added,
            "quantifier": "each" if quantifier else "any", "verdicts": [left["verdict"], right["verdict"]],
            "cases": cases, "summary": _reachability_summary(cases, initials, scope, case_ids)}
