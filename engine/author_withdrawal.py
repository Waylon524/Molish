"""Recheck positive static evidence joins after taking one study out of the corpus."""

import re
from collections import defaultdict
from dataclasses import replace

from author import Initial
from author_explain import call_text
from finite03 import cbor
from molish04 import dg


def source_units(sources, source_groups):
    """Connect shared locators, explicit DOI/PMID identifiers and curated duplicates."""
    groups = defaultdict(set)
    for name, (_, _, _, record, _, locator, _) in sources.items():
        groups[("locator", locator)].add(name)
        for text in (record, locator):
            doi = re.fullmatch(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)", text, re.I)
            pmid = re.fullmatch(r"(?:PMID\s*:?\s*|https?://pubmed\.ncbi\.nlm\.nih\.gov/)(\d+)/?", text, re.I)
            if doi:
                groups[("doi", doi[1].lower())].add(name)
            if pmid:
                groups[("pmid", pmid[1])].add(name)
    for i, group in enumerate(source_groups):
        if not isinstance(group, (list, tuple)) or len(group) < 2 or any(
                not isinstance(name, str) or name not in sources for name in group) or len(set(group)) != len(group):
            raise ValueError("sourceGroups entries must list at least two distinct known source names")
        groups[("group", i)].update(group)
    neighbors = defaultdict(set)
    for group in groups.values():
        first = min(group)
        neighbors[first].update(group)
        for name in group:
            neighbors[name].add(first)
    units = {}
    for name in sources:
        if name in units:
            continue
        members, pending = {name}, [name]
        while pending:
            new = neighbors[pending.pop()] - members
            members.update(new)
            pending.extend(new)
        unit = tuple(sorted(members))
        units.update(dict.fromkeys(unit, unit))
    return units


def _supported_target(model, guards):
    static = {rid for name, (rid, _) in model.relations.items() if name not in model.dynamic_keys}
    slots = {model.slots[name][0] for name in model.readonly_slots}
    counters = {c.id for c in model.counters.values() if c.readonly}
    includes_fact = False
    for guard in guards:
        op = guard[0]
        if op == 2 and guard[1] in static:
            includes_fact = True
        elif op == 9 or (op == 0 and guard[1] in slots):
            continue
        elif op == 7 and all(counter in counters for expr in guard[2:] for counter, _ in expr[2]):
            continue
        else:
            return False
    return includes_fact


def is_evidence_join(model, query):
    target, disabled = model.queries[query]
    return not disabled and _supported_target(model, target[1])


def _support(claims, state, engine, excluded):
    if not claims:
        return {"basis": "author-declared", "sources": [], "assumptions": []}
    evidence, assumptions = set(), set()
    for source, kind, scope in claims:
        if source in excluded or not all(state[0][engine.slot_id[slot]] == value for slot, value in scope):
            continue
        (assumptions if kind == "assumption" else evidence).add(source)
    basis = "cited" if evidence else "assumption" if assumptions else "missing"
    return {"basis": basis, "sources": sorted(evidence), "assumptions": sorted(assumptions)}


def _aggregate(statuses, quantifier):
    decisive, opposite = ("no-match", "match") if quantifier == "each" else ("match", "no-match")
    if decisive in statuses:
        return decisive
    return opposite if all(s == opposite for s in statuses) else "undetermined"


def withdraw_source(model, package, engine, report, source, query, *, max_checks=100_000, max_initials=None,
                    budget=100_000, source_groups=()):
    """Return evidence-table proofs. A missing evidence match leaves the biology open."""
    from molish import check_queries

    if query not in model.queries:
        raise ValueError(f"unknown withdrawal query {query}")
    if not 1 <= budget < 2**32 or not 1 <= max_checks < 2**32:
        raise ValueError("withdrawal budgets must be positive 32-bit integers")
    if max_initials is not None and not 1 <= max_initials < 2**32:
        raise ValueError("max-initials must be a positive 32-bit integer")
    if source not in model.sources:
        raise ValueError(f"unknown withdrawal source {source}")
    units = source_units(model.sources, source_groups)
    aliases = list(units[source])
    target, _ = model.queries[query]
    formal = report["queries"][query]
    result = {"source": source, "withdrawnSources": aliases, "query": query, "modelDigest": dg(package).hex(),
              "formalVerdict": formal["verdict"], "scope": "positive-static-facts",
              "quantifier": "each" if model.query_quantifiers[query] else "any"}
    shared = [list(unit) for unit in dict.fromkeys(units.values()) if len(unit) > 1]
    if shared:
        result["sourceGroups"] = shared
    if not is_evidence_join(model, query):
        return result | {"status": "unsupported-target", "complete": False,
                         "reason": "requires a positive static fact join, optionally with entity inequality or "
                                   "read-only state/counter conditions; mechanism and absence queries are separate"}

    relations = {guard[1] for guard in target[1] if guard[0] == 2}
    facts = sorted(fact for fact in model.static_facts if fact[0] in relations)
    claims = defaultdict(list)
    for author, kind, stance, claim, scope in model.citations:
        if claim[0] == 2 and claim[1] in relations and stance == "supports":
            claims[(claim[1], tuple(claim[2]))].append((author, kind, scope))
    excluded = set(aliases)
    initials = {dg(cbor(start)).hex(): start for start in engine.start}
    selected = list(initials)[:max_initials]
    alternatives = {}
    for case in model.alternatives or [Initial()]:
        state, = replace(model, alternatives=[case]).initial_states()
        alternatives[dg(cbor(state)).hex()] = case

    # Group contexts with the same applicable facts so each view is solved just once.
    # Original case IDs hash only the initial state and survive the projection.
    groups = defaultdict(set)
    cases = {cid: {"caseId": cid} for cid in initials}
    for cid in selected:
        for side, omit in (("before", ()), ("after", excluded)):
            kept = tuple(fact for fact in facts if _support(claims[fact], initials[cid], engine, omit)["basis"] != "missing")
            cases[cid][side] = {"view": kept}
            groups[kept].add(cid)

    views, checked, charged = [], {}, 0
    for kept, ids in groups.items():
        if charged + 1 >= budget:
            break
        evidence = replace(model, static_facts=set(kept), rules={}, sources={}, citations=[], invariants={},
                           alternatives=[alternatives[cid] for cid in selected if cid in ids],
                           queries={query: (target, [])}, expectations={}, scoped_expectations=[])
        blob, evaluator = evidence.package()
        verification = check_queries(evidence, blob, evaluator, max_checks=min(max_checks, budget - charged - 1),
                                     all_initials=True)
        outcome = verification["queries"][query]
        charged += 1 + outcome["stats"]["checks"]
        checked[kept] = len(views), {case["caseId"]: case for case in outcome["cases"]}
        views.append({"modelCbor": blob.hex(), "queryCbor": outcome["queryCbor"], "resultCbor": outcome["resultCbor"]})

    names = {rid: name for name, (rid, _) in model.relations.items()}
    labels = {i: name for name, (i, _) in model.entities.items()}
    for cid, record in cases.items():
        for side in ("before", "after"):
            view = checked.get(record.get(side, {}).get("view"))
            if view is None:
                record[side] = {"status": "undetermined", "stop": "analysis budget" if cid in selected else "initial limit"}
                continue
            index, answers = view
            answer = answers[cid]
            status = {"YES": "match", "NO": "no-match", "UNKNOWN": "undetermined"}[answer["verdict"]]
            detail = record[side] = {"status": status, "view": index}
            if status == "undetermined":
                detail["stop"] = answer["stop"]
            if status != "match":
                continue
            binding = answer.get("targetBinding", {})
            terms = [model.entities[binding[name]][0] for name in model.target_parameters[query]]
            detail["binding"] = binding
            premises = []
            for guard in target[1]:
                if guard[0] == 2:
                    rid, args = guard[1], engine.args(guard[2], terms)
                    references = claims[(rid, tuple(args))]
                    before = _support(references, initials[cid], engine, ())
                    after = _support(references, initials[cid], engine, excluded)
                    premises.append({"fact": call_text(names[rid], [labels[arg] for arg in args]),
                                     "before": before, "after": after})
            detail["premises"] = premises
            detail["witnessBasis"] = ("cited-facts" if all(p[side]["basis"] == "cited" for p in premises)
                                      else "includes-assumptions")

    results = list(cases.values())
    for side in ("before", "after"):
        result[side] = _aggregate([case[side]["status"] for case in results], result["quantifier"])
    complete = all(case[side]["status"] != "undetermined" for case in results for side in ("before", "after"))
    return result | {"status": "complete" if complete else "partial", "complete": complete, "cases": results,
                     "views": views, "checks": charged, "budget": budget}


def withdrawal_lines(analysis):
    heading = f"withdraw {', '.join(analysis['withdrawnSources'])} from {analysis['query']}"
    if analysis["status"] == "unsupported-target":
        return [f"{heading}: {analysis['reason']} (formal {analysis['formalVerdict']})"]
    lines = [f"{heading}: evidence {analysis['before']} -> {analysis['after']} ({analysis['status']}; "
             f"original model {analysis['formalVerdict']})"]
    for number, case in enumerate(analysis["cases"], 1):
        before, after = case["before"], case["after"]
        lines.append(f"  #{number}: {before['status']} -> {after['status']}")
        if after.get("binding"):
            lines.append(f"    remaining binding: {after['binding']}")
        seen = set()
        for row in before.get("premises", []) + after.get("premises", []):
            if row["fact"] in seen:
                continue
            seen.add(row["fact"])
            remaining = row["after"]
            detail = ", ".join(remaining["sources"] + remaining["assumptions"])
            lines.append(f"    {row['fact']}: {remaining['basis']}" + (f" ({detail})" if detail else ""))
    return lines
