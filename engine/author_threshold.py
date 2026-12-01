"""Find the first reachable tick of a structurally monotone family of ordinary queries."""

from dataclasses import replace

from author import unique
from author_counts import natural
from author_readouts import exact_value
from finite03 import cbor
from molish04 import dg


def threshold_family(model, zero, one, maximum):
    try:
        (sorts, first), bans = model.queries[zero]
        (other_sorts, second), other_bans = model.queries[one]
    except KeyError as error:
        raise ValueError(f"unknown threshold query {error.args[0]}") from None
    if (sorts != other_sorts or model.query_quantifiers[zero] != model.query_quantifiers[one]
            or model.forbidden(bans) != model.forbidden(other_bans)):
        raise ValueError("threshold queries must share parameter types, quantifier and interventions")
    # Keep all non-changing conditions, including history, exactly as compiled.
    fixed = [guard for guard in first if guard in second]

    def changing(guards):
        indexed = {}
        for g in guards:
            if g in fixed:
                continue
            if g[0] != 7 or g[1] not in (2, 3, 4, 5):
                raise ValueError("threshold may only widen current-state counter inequalities")
            _, op, a, b = g
            key = cbor([op, a[0], a[2], b[0], b[2]])
            if key in indexed:
                raise ValueError("ambiguous matching threshold inequalities")
            indexed[key] = g
        return indexed

    left, right = changing(first), changing(second)
    if not left or left.keys() != right.keys():
        raise ValueError("threshold queries must differ only by widening constants on matching inequalities")
    changes = []
    for key, guard in left.items():
        _, op, a, b = guard
        change_a, change_b = right[key][2][1] - a[1], right[key][3][1] - b[1]
        # For A + a <= B + b the margin is b - a. The reverse order uses a - b.
        change_margin = change_b - change_a
        if (change_margin if op in (2, 3) else -change_margin) <= 0:
            raise ValueError("each changing threshold inequality must widen with every tick")
        if abs(b[1] - a[1] + maximum * change_margin) >= 2**32:
            raise ValueError("threshold widening exceeds the unsigned wire range through MAX")
        changes.append((guard, change_a, change_b))
    labels = {cbor(g): label for g, label in model.query_conditions[zero]}

    def at(tick):
        conditions = [(g, labels[cbor(g)]) for g in fixed]
        for guard, change_a, change_b in changes:
            _, op, a, b = guard
            x, y = a[1] + tick * change_a, b[1] + tick * change_b
            # Beyond a literal crossing zero, move the difference to the opposite side.
            if min(x, y) < 0 or max(x, y) >= 2**32:
                x, y = max(0, x - y), max(0, y - x)
            trial = [7, op, [a[0], x, a[2]], [b[0], y, b[2]]]
            conditions.append((trial, f"{labels[cbor(guard)]} (threshold tick {tick})"))
        return [sorts, unique([g for g, _ in conditions])], conditions

    return at, bans


def minimum_threshold(model, package, engine, request, *, budget=100_000, max_checks=100_000,
                      max_initials=None, closure_only=False):
    """ZERO and ONE describe the target at consecutive ticks. STEP only scales reported values."""
    from molish import check_queries

    if isinstance(request, str) or len(request) not in (3, 4):
        raise ValueError("--threshold expects ZERO_QUERY ONE_TICK_QUERY MAX_TICKS [STEP]")
    zero, one, raw_max, *scale = request
    maximum = natural(str(raw_max))
    try:
        step = exact_value(scale[0]) if scale else 1
        if step <= 0:
            raise ValueError()
    except (ValueError, ZeroDivisionError):
        raise ValueError("threshold STEP must be an exact positive rational") from None
    for value in (budget, max_checks):
        if type(value) is not int or not 1 <= value < 2**32:
            raise ValueError("analysis-budget and max-checks must be positive 32-bit integers")
    at, bans = threshold_family(model, zero, one, maximum)
    report = {"zeroQuery": zero, "oneTickQuery": one, "maxTicks": maximum, "step": str(step),
              "modelDigest": dg(package).hex(), "quantifier": "each" if model.query_quantifiers[zero] else "any",
              "budget": budget, "checks": 0, "solverChecks": 0, "probes": [], "boundaries": {},
              "complete": False, "status": "undetermined", "minimumTick": None, "minimumValue": None}

    def probe(tick):
        available = budget - report["checks"]
        if available <= 1:
            report["stop"] = "analysis budget"
            return "UNKNOWN"
        target, conditions = at(tick)
        trial = replace(model, queries={zero: (target, bans)}, query_conditions={zero: conditions},
                        invariants={}, expectations={}, scoped_expectations=[])
        row = check_queries(trial, package, engine, max_checks=min(available - 1, max_checks),
                            max_initials=max_initials, closure_only=closure_only)["queries"][zero]
        checks = row["stats"]["checks"]
        report["solverChecks"] += checks
        report["checks"] += 1 + checks
        verdict = row["verdict"]
        report["probes"].append({"tick": tick, "verdict": verdict, "checks": checks})
        if verdict == "UNKNOWN":
            report["stop"] = row["stop"]
        else:
            # Only the tightest verified lower/upper bounds need proof envelopes.
            side = "upperYes" if verdict == "YES" else "lowerNo"
            report["boundaries"][side] = {"tick": tick, "value": str(tick * step), "verdict": verdict,
                                          "queryCbor": row["queryCbor"], "resultCbor": row["resultCbor"]}
        return verdict

    low, high = -1, maximum
    # Prove the upper bound first. Zero will be probed if needed for minimality.
    verdict = probe(high)
    if verdict == "NO":
        report.update(complete=True, status="none-in-range")
    elif verdict == "YES":
        while high - low > 1:
            mid = (low + high) // 2
            verdict = probe(mid)
            if verdict == "UNKNOWN":
                return report
            if verdict == "YES":
                high = mid
            else:
                low = mid
        report.update(complete=True, status="minimum", minimumTick=high, minimumValue=str(high * step))
    return report


def threshold_lines(report):
    pair = f"{report['zeroQuery']} -> {report['oneTickQuery']}"
    if report["complete"] and report["status"] == "minimum":
        result = f"minimum {report['minimumValue']} (tick {report['minimumTick']})"
    elif report["complete"]:
        result = f"no reachable tick in [0, {report['maxTicks']}]"
    else:
        result = f"UNKNOWN ({report['stop']})"
    return [f"threshold {pair}: {result}; {len(report['probes'])} probes, {report['checks']}/{report['budget']} checks"]
