"""Optional exact readout-to-initial-state mappings. All proofs consume ordinary MolIR."""

from dataclasses import replace
from graphlib import CycleError, TopologicalSorter

from author import Initial
from author_readouts import exact_value, nonempty, object_fields
from finite03 import cbor
from molish04 import dg


def names_list(row, key):
    values = row.get(key, [])
    if not isinstance(values, list) or not all(isinstance(s, str) and s.strip() for s in values):
        raise ValueError(f"{key} must be a list of names")
    if len(set(values)) != len(values):
        raise ValueError(f"duplicate name in {key}")
    return values


def guard_reads(guards):
    """Symbols a conjunction can inspect; author event names survive specialization."""
    reads = set()
    for guard in guards:
        op = guard[0]
        if op == 0:
            reads.add(("slot", guard[1]))
        elif op in (2, 3, 8):
            reads.add(("relation", guard[1]))
        elif op == 7:
            reads.update(("count", key) for expr in guard[2:] for key, _ in expr[2])
        elif op in (10, 13):
            reads.add(("event", guard[1][1]))
            if op == 13:
                reads.update(guard_reads(guard[2]))
        elif op in (11, 14):
            reads.update(("event", event[1]) for event in guard[1])
        elif op == 12:
            reads.update(guard_reads(guard[2]))
    return reads


def affected_targets(model, counter):
    """Conservative transitive symbol dependencies, independent of search budgets."""
    flow = []
    for name, (rule, _) in model.rules.items():
        reads, writes = guard_reads(rule[3]), {("event", name)}
        for op, key, *args in rule[4]:
            symbol = ("count" if op == 3 else "slot" if op == 0 else "relation", key)
            writes.add(symbol)
            # Counter bounds, relation keys and interventions on slot entry can block a step.
            reads.add(symbol)
            if op == 3:
                reads.update(("count", term) for term, _ in args[1][2])
        flow.append((reads, writes))
    changed = {("count", model.counters[counter].id)}
    prior_size = 0
    while len(changed) != prior_size:
        prior_size = len(changed)
        for reads, writes in flow:
            if changed & reads:
                changed.update(writes)
    targets = {k: target for k, (target, _) in model.queries.items()} | model.invariants
    return sorted(name for name, (_, guards) in targets.items() if guard_reads(guards) & changed)


def prepare_inputs(doc, model, select):
    """Validate immutable evidence endpoints, conversions and patch scope on the original model."""
    endpoints = {}
    for row in doc["readouts"]:
        if "frame" in row:
            nonempty(row["frame"], "frame")
        extra = names_list(row, "sources")
        if any(name not in model.sources for name in extra):
            raise ValueError(f"unknown upstream source in {row['id']}")
        via = names_list(row, "via")
        if (via or extra or row["outcome"] == "measured") and not row.get("values"):
            raise ValueError(f"{row['id']} needs quantitative values")
        for arm in row.get("values", {}):
            endpoints[row["id"] + "." + arm] = (row, arm)

    def endpoint(name):
        nonempty(name, "endpoint")
        if name not in endpoints:
            raise ValueError(f"unknown measured endpoint {name!r}")
        row, arm = endpoints[name]
        if not row.get("unit") or not row.get("frame"):
            raise ValueError(f"endpoint {name} requires unit and frame")
        return row, arm

    rows = {row["id"]: row for row in doc["readouts"]}
    dependencies = {key: [endpoint(via)[0]["id"] for via in row.get("via", [])] for key, row in rows.items()}
    try:
        order = list(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise ValueError("cyclic readout provenance: " + " -> ".join(error.args[1])) from None
    for key in order:
        row = rows[key]
        sources = {row["source"], *row.get("sources", [])}
        upstream = set(row.get("via", []))
        for dependency in dependencies[key]:
            sources.update(rows[dependency]["evidenceSources"])
            upstream.update(rows[dependency].get("upstreamEndpoints", []))
        row["evidenceSources"] = sorted(sources)
        if upstream:
            row["upstreamEndpoints"] = sorted(upstream)

    mappings = doc.get("inputs", [])
    if not isinstance(mappings, list):
        raise ValueError("inputs must be a list")
    prepared, seen, patched = [], set(), set()
    conversions = {}
    for i, item in enumerate(mappings, 1):
        try:
            object_fields(item, ("counter", "whenInitial", "take", "unit", "frame", "targetUnit", "scale"), ("minus",))
            name = nonempty(item["counter"], "counter")
            counter = model.counters.get(name)
            if not counter or not counter.readonly:
                raise ValueError(f"{name} must be a declared readonly counter")
            patched.add(("count", counter.id))
            if counter.unit != item["targetUnit"]:
                raise ValueError(f"targetUnit must equal the {name} counter unit {counter.unit!r}")
            scale = exact_value(item["scale"])
            if scale <= 0 or (item["unit"] == counter.unit and scale != 1):
                raise ValueError("scale must be positive and must be one for identical units")
            units = (nonempty(item["unit"], "unit"), counter.unit)
            if conversions.setdefault(units, scale) != scale:
                raise ValueError("inconsistent scales for the same unit conversion")
            conversions[units[::-1]] = 1 / scale
            cases = select(item["whenInitial"])
            origin, amounts = set(), []
            for key in ("take", "minus"):
                if key not in item:
                    continue
                ref = item[key]
                row, arm = endpoint(ref)
                if (row["unit"], row["frame"]) != (item["unit"], item["frame"]):
                    raise ValueError(f"incompatible unit or reference frame at {ref}")
                if key == "take":
                    # Only the sampled arm constrains the scope of an addressable model input.
                    scope = row["caseIds"] if arm == "sample" else row["reference"].get("caseIds")
                    if scope is not None and not set(cases).issubset(scope):
                        raise ValueError(f"input scope outside source cases at {ref}")
                amounts.append(exact_value(row["values"][arm]))
                origin.add(ref)
                origin.update(row.get("upstreamEndpoints", []))
            value = (amounts[0] - sum(amounts[1:])) * scale
            if value.denominator != 1 or not 0 <= value <= counter.maximum:
                raise ValueError(f"input {value} is outside the exact integer range of {name}")
            cells = {(case, name) for case in cases}
            if seen & cells:
                raise ValueError(f"overlapping input assignments to {name}")
            seen.update(cells)
            sources = {s for key in origin for s in endpoints[key][0]["evidenceSources"]}
            prepared.append({**item, "scale": str(scale), "value": int(value), "baseCaseIds": list(cases),
                             "endpoints": sorted(origin), "sources": sorted(sources)})
        except ValueError as error:
            raise ValueError(f"input {i}: {error}") from None
    if patched:
        selectors = {item["whenInitial"] for item in prepared}
        for row in doc["readouts"]:
            selectors.add(row["whenInitial"])
            if "whenInitial" in row["reference"]:
                selectors.add(row["reference"]["whenInitial"])
        for selector in selectors - {"all"}:
            if patched & guard_reads(model.initial_conditions(selector)):
                raise ValueError(f"initial selector reads a mapped counter: {selector}")
    return prepared


def materialize(model, package, engine, doc):
    by_case = {}
    for row in doc["inputs"]:
        for case in row["baseCaseIds"]:
            by_case.setdefault(case, {})[row["counter"]] = row["value"]

    def case_id(case):
        state, = replace(model, alternatives=[case]).initial_states()
        return dg(cbor(state)).hex()

    cases, case_map = [], {}
    for case in model.alternatives or [Initial()]:
        base = case_id(case)
        updated = replace(case, counts=case.counts | by_case.get(base, {}))
        case_map[base] = case_id(updated)
        cases.append(updated)
    if len(set(case_map.values())) != len(case_map):
        raise ValueError("input mappings would collapse distinct initial cases")
    bound, result, runtime = model, package, engine
    if any(k != v for k, v in case_map.items()):
        bound = replace(model, alternatives=cases)
        result, runtime = bound.package()

    def remap(record):
        return {**record, "caseIds": sorted(case_map[k] for k in record["caseIds"])}

    rows = [dict(remap(row), reference=remap(row["reference"]) if "caseIds" in row["reference"]
                 else row["reference"]) for row in doc["readouts"]]
    targets = {name: affected_targets(model, name) for name in {row["counter"] for row in doc["inputs"]}}
    mappings = [{**row, "caseIds": [case_map[k] for k in row["baseCaseIds"]],
                 "affectedTargets": targets[row["counter"]]} for row in doc["inputs"]]
    report = {"baseModelDigest": dg(package).hex(), "modelDigest": dg(result).hex(),
              "caseMap": case_map, "mappings": mappings}
    return bound, result, runtime, {**doc, "readouts": rows, "inputReport": report}
