"""Validate optional published readouts and link their conditions to model initial cases."""

import json
import math
from decimal import Decimal
from fractions import Fraction
import re
from pathlib import Path

from finite03 import cbor
from molish04 import dg


OUTCOMES = {"higher", "lower", "similar", "different", "notMeasured", "notReported"}


def object_fields(record, required, optional=()):
    if not isinstance(record, dict):
        raise ValueError("expected a JSON object")
    missing = set(required).difference(record)
    unknown = set(record).difference(required, optional)
    if missing:
        raise ValueError("missing fields: " + ", ".join(sorted(missing)))
    if unknown:
        raise ValueError("unknown fields: " + ", ".join(sorted(unknown)))


def nonempty(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


def distinct_keys(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError(f"duplicate JSON key {key!r}")
        record[key] = value
    return record


def validate_source_groups(groups, model):
    if not isinstance(groups, list):
        raise ValueError("sourceGroups must be a list of source lists")
    members = set()
    for group in groups:
        if not isinstance(group, list) or len(group) < 2:
            raise ValueError("each source group needs at least two distinct sources")
        for name in group:
            nonempty(name, "source alias")
            if name not in model.sources:
                raise ValueError(f"unknown source {name!r} in sourceGroups")
            if name in members:
                raise ValueError(f"duplicate or overlapping source group member {name!r}")
            members.add(name)


def validate_readout_binding(record, query, model):
    parameters = model.target_parameters[query]
    if not parameters:
        if "binding" in record:
            raise ValueError(f"{query} has no query parameters to bind")
        return
    if "binding" not in record:
        raise ValueError(f"{query} requires a complete binding or explicit group binding 'all'")
    binding = record["binding"]
    if binding == "all":
        return
    object_fields(binding, parameters)
    sorts = model.queries[query][0][0]
    group_names = {group_id: name for name, (group_id, _, _) in model.groups.items()}
    for param, sort in zip(parameters, sorts):
        entity = nonempty(binding[param], f"binding for {param}")
        model.group_term(entity, group_names[sort], {})


def exact_value(value):
    """Read an exact finite decimal or fraction without going through binary float."""
    text = str(value)
    if (len(text) > 96 or not re.fullmatch(r"[+-]?[0-9]+(?:/[0-9]+|(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)?", text)
            or ("e" in text.lower() and abs(int(text.lower().split("e")[1])) > 100)):
        raise ValueError(f"expected a finite decimal or fraction, got {text!r}")
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"invalid rational value {text!r}") from None


def load_readouts(path, model, engine):
    """Read a versioned JSON sidecar. No measured value is inferred from model reachability."""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
        doc = json.loads(raw, object_pairs_hook=distinct_keys, parse_float=Decimal)
        v2 = isinstance(doc, dict) and doc.get("version") == 2
        object_fields(doc, ("version", "model"), ("readouts", "sourceGroups", "inputs") if v2 else ("readouts", "sourceGroups"))
        if type(doc["version"]) is not int or doc["version"] not in (1, 2):
            raise ValueError("expected readouts version 1 or 2")
        if doc["model"] != model.name:
            raise ValueError(f"readouts must name model {model.name!r}")
        if "sourceGroups" in doc:
            validate_source_groups(doc["sourceGroups"], model)
        elif "readouts" not in doc:
            raise ValueError("expected readouts or sourceGroups")
        rows = doc.get("readouts", [])
        if not isinstance(rows, list):
            raise ValueError("readouts must be a list")

        cases = {}

        def select(selector):
            nonempty(selector, "whenInitial")
            if selector not in cases:
                matches = ([dg(cbor(start)).hex() for start in engine.start] if selector == "all"
                           else model.initial_case_ids(engine, selector))
                if not matches:
                    raise ValueError(f"no matching initial case for {selector!r}")
                cases[selector] = matches
            return cases[selector]

        linked, seen = [], set()
        for position, row in enumerate(rows, 1):
            try:
                fields = ("id", "source", "figure", "query", "whenInitial", "reference",
                          "readout", "window", "outcome")
                object_fields(row, fields, ("unit", "values", "binding") + (("frame", "via", "sources") if v2 else ()))
                for key in ("id", "source", "figure", "query", "readout", "window", "outcome"):
                    nonempty(row[key], key)
                if row["id"] in seen:
                    raise ValueError(f"duplicate readout id {row['id']!r}")
                seen.add(row["id"])
                if row["source"] not in model.sources:
                    raise ValueError(f"unknown source {row['source']!r}")
                if row["query"] not in model.queries:
                    raise ValueError(f"unknown query {row['query']!r}")
                validate_readout_binding(row, row["query"], model)
                if row["outcome"] not in OUTCOMES and not (v2 and row["outcome"] == "measured"):
                    raise ValueError(f"unknown readout outcome {row['outcome']!r}")
                if "unit" in row:
                    nonempty(row["unit"], "unit")
                if "values" in row:
                    if row["outcome"] in {"notMeasured", "notReported"}:
                        raise ValueError(f"{row['outcome']} cannot carry measured values")
                    paired = row["outcome"] != "measured"
                    object_fields(row["values"], ("sample", "reference") if paired else ("sample",),
                                  () if paired else ("reference",))
                    for arm, value in row["values"].items():
                        if v2:
                            exact_value(value)
                            if isinstance(value, Decimal):
                                row["values"][arm] = str(value)
                        else:
                            if isinstance(value, Decimal):
                                row["values"][arm] = value = float(value)
                            if type(value) is not int and (type(value) is not float or not math.isfinite(value)):
                                raise ValueError("sample and reference values must be finite numbers")
                    sample = row["values"]["sample"]
                    control = row["values"].get("reference", sample)
                    if v2:
                        sample, control = exact_value(sample), exact_value(control)
                    if ((row["outcome"] == "higher" and sample < control) or
                            (row["outcome"] == "lower" and sample > control)):
                        raise ValueError("sample and reference values contradict the reported direction")
                reference = row["reference"]
                if isinstance(reference, dict) and "whenInitial" in reference:
                    object_fields(reference, ("whenInitial",), ("binding",))
                    validate_readout_binding(reference, row["query"], model)
                    reference = {**reference, "caseIds": select(reference["whenInitial"])}
                else:
                    object_fields(reference, ("external",))
                    nonempty(reference["external"], "external reference")
                linked.append({**row, "caseIds": select(row["whenInitial"]), "reference": reference})
            except ValueError as error:
                raise ValueError(f"readout {position}: {error}") from None
        result = {**doc, "readouts": linked}
        if v2:
            from author_readout_inputs import prepare_inputs
            result["inputs"] = prepare_inputs(result, model, select)
        return result
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None


def format_readout(row):
    reference = row["reference"]
    control = reference.get("whenInitial", reference.get("external"))
    sample = row["whenInitial"]
    if "binding" in row:
        sample += f" {row['binding']}"
    if "binding" in reference:
        control += f" {reference['binding']}"
    numbers = ""
    if "values" in row:
        values = row["values"]
        reference_value = f" vs {values['reference']}" if "reference" in values else ""
        numbers = f" ({values['sample']}{reference_value}" + (f" {row['unit']}" if "unit" in row else "") + ")"
    return (f"readout {row['id']} [{row['source']}, {row['figure']}] {row['readout']}: "
            f"{row['outcome']}{numbers}; {row['window']}; {row['query']} at {sample} vs {control}")


def withdrawn_readouts(rows, excluded, query):
    """Compare reported directions only within the same declared measurement and case pair."""
    records = [row for row in rows if row["query"] == query]
    def sources(row):
        return set(row.get("evidenceSources", [row["source"]]))

    excluded = set(excluded)
    remaining = [row for row in records if not sources(row) & excluded]

    def comparison_key(row):
        control = row["reference"]
        if "caseIds" not in control:
            # Free-text external controls are local to their original study.
            return None
        return (row["readout"], row["window"], row.get("unit"), row.get("frame"), row["caseIds"], row.get("binding"),
                control["caseIds"], control.get("binding"))

    findings = []
    for row in records:
        if not sources(row) & excluded:
            continue
        key = comparison_key(row)
        same_direction = []
        comparable = (row["outcome"] in {"higher", "lower"} if "evidenceSources" in row
                      else row["outcome"] not in {"notReported", "notMeasured", "measured"})
        if key is not None and comparable:
            same_direction = [other["id"] for other in remaining
                              if comparison_key(other) == key and other["outcome"] == row["outcome"]
                              and sources(other).isdisjoint(sources(row))]
        finding = {"id": row["id"], "source": row["source"], "outcome": row["outcome"],
                   "remainingSameDirection": same_direction}
        if "evidenceSources" in row:
            finding["withdrawnEvidenceSources"] = sorted(sources(row) & excluded)
        findings.append(finding)
    return findings


def withdrawal_readout_lines(findings):
    for item in findings:
        if item["outcome"] == "measured":
            yield f"  measurement {item['id']} requires reassessment after withdrawal of {', '.join(item['withdrawnEvidenceSources'])}"
            continue
        remaining = ", ".join(item["remainingSameDirection"]) or "none linked"
        yield f"  withdrawn readout {item['id']} ({item['outcome']}); same reported direction elsewhere: {remaining}"


def apply_readout_inputs(model, package, engine, document):
    if not document.get("inputs"):
        return model, package, engine, document
    from author_readout_inputs import materialize
    return materialize(model, package, engine, document)


def affected_inputs(document, excluded_sources, target=None):
    """Return potentially dependent mappings, using evidence ancestry and rule data flow."""
    return [row for row in document.get("inputReport", {}).get("mappings", [])
            if set(excluded_sources).intersection(row["sources"])
            and (target is None or target in row["affectedTargets"])]
