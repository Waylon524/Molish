"""Model-scoped author annotations for comparing external concepts across reports."""

from collections import defaultdict
import json
from pathlib import Path
import re

from author_readouts import distinct_keys, object_fields
from molish04 import dg, parse


def identifier(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*:[^\s:]+", value):
        raise ValueError(f"{name} must be a namespace:accession identifier")
    return value


def validated_refs(doc, model_name, digest, names):
    object_fields(doc, ("version", "model", "modelDigest", "entities"))
    if type(doc["version"]) is not int or doc["version"] != 1:
        raise ValueError("expected entity-refs version 1")
    if doc["model"] != model_name or doc["modelDigest"] != digest:
        raise ValueError("entity refs do not match the effective model name and modelDigest")
    entities = doc["entities"]
    if not isinstance(entities, dict):
        raise ValueError("entity refs require an entities object keyed by local names")
    if unknown := entities.keys() - set(names):
        raise ValueError("unknown local entities in entity refs: " + ", ".join(sorted(unknown)))
    rows = {}
    for name, record in sorted(entities.items()):
        object_fields(record, ("kind", "taxon", "id"), ("homologousTo",))
        kind, taxon = record["kind"], record["taxon"]
        if not isinstance(kind, str) or not re.fullmatch(r"[a-z][a-z0-9_-]*", kind):
            raise ValueError(f"invalid concept kind at {name}")
        # null is an unknown taxon; 'independent' is an explicit taxon-independent concept.
        if taxon is not None and taxon != "independent":
            identifier(taxon, "taxon")
        external = identifier(record["id"], "id")
        related = record.get("homologousTo", [])
        if not isinstance(related, list):
            raise ValueError("homologousTo must contain external identifiers")
        homologs = [identifier(ref, "homologousTo") for ref in related]
        if external in homologs or len(homologs) != len(set(homologs)):
            raise ValueError(f"duplicate or self homology at {name}")
        rows[name] = {"id": external, "kind": kind, "taxon": taxon}
        if homologs:
            rows[name]["homologousTo"] = sorted(homologs)
    normalized = dict(doc, entities=rows)
    content = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {**normalized, "refsDigest": dg(content).hex(), "unmapped": sorted(set(names) - rows.keys())}


def load_entity_refs(path, model, package):
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=distinct_keys)
        return validated_refs(doc, model.name, dg(package).hex(), model.entities)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None


def compare_entity_refs(left_report, right_report):
    """Return concept groups; each side keeps its own model and individual names."""
    def read_side(report):
        if not isinstance(report, dict) or not isinstance(report.get("modelCbor"), str):
            raise ValueError("compare-refs expects a check report containing modelCbor")
        package = bytes.fromhex(report["modelCbor"])
        digest = dg(package).hex()
        if digest != report.get("modelDigest"):
            raise ValueError("entity refs report model digest mismatch")
        core = parse(parse(package, 0)[0], 0, 3)
        names = [row[2] for row in core[0][0]]
        model_name = core[0][3][0][2]
        mapping = report.get("entityRefs")
        if not isinstance(mapping, dict) or report.get("model") != model_name:
            raise ValueError("compare-refs requires a check report containing matching entityRefs")
        doc = {k: v for k, v in mapping.items() if k not in ("refsDigest", "unmapped")}
        validated = validated_refs(doc, model_name, digest, names)
        if mapping != validated:
            raise ValueError("entity refs report content digest or unmapped names disagree")
        concepts, homologs = defaultdict(list), defaultdict(set)
        for name, row in validated["entities"].items():
            key = (row["id"], row["kind"], row["taxon"])
            concepts[key].append(name)
            homologs[key].update(row.get("homologousTo", ()))
        return validated, concepts, homologs

    left, lhs, llinks = read_side(left_report)
    right, rhs, rlinks = read_side(right_report)

    def side(mapping):
        return {k: mapping[k] for k in ("model", "modelDigest", "refsDigest", "unmapped")}

    def group(key, names):
        external, kind, taxon = key
        return {"id": external, "kind": kind, "taxon": taxon, "instances": names}

    result = {"left": side(left), "right": side(right),
              "sameConcept": [], "declaredHomology": [], "unresolvedContext": []}
    # Index by accession, including reverse links, to avoid a cross-product of all concepts.
    by_id, reverse = defaultdict(list), defaultdict(list)
    for key in rhs:
        by_id[key[0]].append(key)
        for related in rlinks[key]:
            reverse[related].append(key)
    for a, names in lhs.items():
        candidates = dict.fromkeys([*by_id[a[0]], *reverse[a[0]]])
        for related in sorted(llinks[a]):
            candidates.update(dict.fromkeys(by_id[related]))
        for b in candidates:
            if a[0] == b[0]:
                relation = "sameConcept" if a == b and a[2] is not None else "unresolvedContext"
            elif a[1] == b[1]:
                relation = "declaredHomology"
            else:
                relation = "unresolvedContext"
            result[relation].append({"left": group(a, names), "right": group(b, rhs[b])})
    return result
