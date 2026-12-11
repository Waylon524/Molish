"""Attribute checked results to formal premises, model assumptions and scoped evidence.

This is a view over check_queries output. It never searches for another mechanism,
silently promotes a citation to a premise, or treats a trace as a necessity proof.
"""

from author_explain import WitnessExplanation, call_text, history_explanation
from finite import cbor
from molir import (AF_CASE, TEMPORAL_QUERY_PREFIX, applicable_claim_ids, dg, parse,
                   replay_witness)
from temporal_bindings import HISTORY_OPS


def _result(model, report, name):
    if name in report.get("theorems", {}):
        return "theorem", report["theorems"][name]
    if name in getattr(model, "inevitable", ()):
        for analysis in report.get("mustReach", ()):
            if analysis["target"] == name:
                return "inevitable", analysis
        raise ValueError(f"missing all-path result for {name}")
    if name in report["queries"]:
        return "query", report["queries"][name]
    if name in report["invariants"]:
        kind = "lemma" if name in getattr(model, "lemma_premises", {}) else "invariant"
        return kind, report["invariants"][name]["violation"]
    raise ValueError(f"unknown dependency target {name}")


def _explain(model, engine, claims):
    labels = {i: key for key, (i, _) in model.entities.items()}
    markers = {rid: (key, label) for key, field in model.fields.items()
               for rid, label in zip(field.relations, field.values[1:] or field.values)}
    return WitnessExplanation(model, engine, labels, markers, claims)


def _trace(model, package, engine, name, outcome, row, start, cid, explainer, applicable):
    """Use existing annotations, or reconstruct them from the submitted witness."""
    if "goalConditions" in row:
        return row
    trace = {"events": [dict(event) for event in row["events"]]}
    if row.get("kind") in ("cycle", "deadlock"):
        # AF counterexamples never satisfy the target. Only event guards are premises.
        raw = parse(bytes.fromhex(row["resultCbor"]), AF_CASE)[-1]
        events, states = [], [start]
        disabled = model.forbidden(model.queries[name][1])
        for rid, args in (raw[0] if row["kind"] == "cycle" else raw):
            successor, delta = engine.step(states[-1], rid, args, disabled)
            states.append(successor)
            events.append((rid, args, delta))
        explainer.annotate(trace, states, events, [[], []], [], applicable)
    else:
        query, result = (bytes.fromhex(outcome[k]) for k in ("queryCbor", "resultCbor"))
        temporal = query.startswith(TEMPORAL_QUERY_PREFIX)
        if temporal:
            from author_temporal import verify_temporal_case
            monitor, _, checked = verify_temporal_case(package, query, result, cid)
            history, events, _, binding = checked
            states = [monitor.biological(state) for state in history]
        else:
            states, events, _, binding = replay_witness(package, query, result, cid)
        binders, guards = model.invariants[name] if name in model.invariants else model.queries[name][0]
        target = [binders, [g for g in guards if g[0] not in HISTORY_OPS]]
        explainer.annotate(trace, states, events, target, binding, applicable)
        if temporal:
            conditions = [(model.wire_guard(g), text) for g, text in model.query_conditions[name]]
            trace["goalConditions"].extend(history_explanation(conditions, events, history, monitor, binding))
    return trace


def _proof(row, model, kind):
    """Keep proof edges for chains and compositions, without duplicating state tables."""
    if kind == "theorem":
        checks = [{**check, "rule": model.compiled_rules[check["ruleId"]][0]} for check in row["ruleChecks"]]
        return {"kind": "induction", "scope": row["scope"], "comparison": row["comparison"],
                "expression": row["expression"], "ruleChecks": checks,
                "checkedRules": sorted({check["rule"] for check in checks})}
    if kind == "inevitable":
        proof = {k: row[k] for k in ("kind", "loopStart", "rankedStates") if k in row}
        if row["kind"] == "rank":
            proof["checkedRules"] = list(model.rules) if row["rankedStates"] else []
        return proof
    if row["verdict"] == "YES":
        return {"kind": "counterexample" if kind in ("invariant", "lemma") else "witness"}
    for field in ("populationProof", "numericProof"):
        if field in row:
            details = row[field]
            return {"kind": details["kind"], "checkedRules": list(model.rules), "details": details}
    if "derivation" in row:
        return {"kind": "derivation", "checkedRules": row["derivation"]["rules"], **row["derivation"]}
    if "conservation" in row:
        info = row["conservation"]
        return {"kind": "conservation", "equality": info["equality"], "initialValue": info["initialValue"],
                "checkedRules": sorted({r["rule"] for r in info["ruleDeltas"]})}
    if "unreachableChain" in row or "countBound" in row:
        field = "unreachableChain" if "unreachableChain" in row else "countBound"
        details = row[field]
        parts = [details] if field == "unreachableChain" else details["excludedMembers"]
        writers = {w["rule"] for part in parts for step in part["steps"] for w in step.get("writers", [])}
        return {"kind": field, "checkedRules": sorted(writers), **details}
    for key in ("unwrittenCondition", "keyConflict", "capacityBound", "localProof"):
        if key in row:
            proof = {"kind": key, "details": row[key]}
            if key in ("capacityBound", "localProof"):
                proof["checkedRules"] = list(model.rules)
            return proof
    if "closureSize" in row:
        return {"kind": "closure", "closureSize": row["closureSize"], "checkedRules": list(model.rules)}
    raise ValueError("missing checked proof for dependency report")


def _subject(claim):
    target = claim["target"]
    if "rule" in target:
        return "rule", target["rule"]
    if "entity" in target:
        return "entity", target["entity"]
    return "fact", call_text(target["relation"], target["arguments"])


def _trace_premises(proof, trace, entities):
    """Preserve step provenance and separate model facts from conditions established by events."""
    initial, static = {}, {}
    rules = {}
    proof["steps"] = []
    for step, event in enumerate(trace["events"], 1):
        rules.setdefault(event["rule"], []).append(step)
        entities.update(event["binding"])
        proof["steps"].append({"step": step, "rule": event["rule"], "binding": event["binding"],
                               "conditions": event["explanation"]["conditions"]})
    proof["witnessRules"] = list(rules)
    proof["goalConditions"] = trace["goalConditions"]
    for row in [*proof["steps"], {"step": "goal", "conditions": trace["goalConditions"]}]:
        for condition in row["conditions"]:
            if condition["basis"] in ("static table", "absent from static table"):
                table = static
            elif condition.get("sinceStep") == 0 and "matchingSteps" not in condition:
                table = initial
            else:
                continue
            table.setdefault(condition["test"], []).append(row["step"])
    proof["initialConditions"] = list(initial)
    proof["staticConditions"] = list(static)
    return {**{("rule", k): v for k, v in rules.items()},
            **{("fact", k): v for k, v in static.items()},
            **{("initial", k): v for k, v in initial.items()}}


def _participants(model, name, row, trace, labels):
    """Read entity constants and slot owners from typed guards, never by matching display text."""
    entities = set(row.get("targetBinding", {}).values())
    if trace is None:
        return entities
    guards = [g for ev in trace["events"] for g in model.rules[ev["rule"]][0][3]]
    if row.get("kind") not in ("cycle", "deadlock"):
        target = model.invariants[name] if name in model.invariants else model.queries[name][0]
        guards.extend(target[1])
    owners = {slot: owner for slot, owner, _ in model.slots.values()}
    for guard in guards:
        op = guard[0]
        if op == 0:
            entities.add(owners[guard[1]])
        elif op in (2, 3, 4, 8, 9):
            terms = guard[1:] if op in (4, 9) else guard[-1]
            entities.update(labels[i] for tag, i in terms if tag == 0)
    return entities


def _attribute(proof, claims, trace, entities):
    premises = _trace_premises(proof, trace, entities) if trace is not None else {
        ("rule", name): [] for name in proof.get("checkedRules", ())}
    for name, value in proof.get("initialCounters", {}).items():
        premises["initial", f"{name} == {value}"] = []
    if "equality" in proof:
        premises["initial", proof["equality"]] = []
    by_subject = {}
    for claim in claims:
        by_subject.setdefault(_subject(claim), []).append(claim)
    used_claims = set()
    if trace is not None:
        used_claims = {ref["id"] for event in trace["events"] for ref in event["explanation"]["ruleClaims"]}
    for entity in sorted(entities):
        if ("entity", entity) in by_subject:
            premises["entity", entity] = []
    evidence, assumptions = [], []
    for (category, subject), steps in premises.items():
        # A claim about a present relation never supports a negative membership test.
        refs = by_subject.get((category, subject), [])
        if category == "rule" and trace is not None:
            refs = [ref for ref in refs if ref["id"] in used_claims]
        if category == "initial" and not subject.startswith("not "):
            refs = by_subject.get(("fact", subject), [])
        evidence.extend(refs)
        support = [c for c in refs if c["stance"] == "supports"]
        assumed = [c["id"] for c in support if c["kind"] == "assumption"]
        if not support or assumed:
            entry = {"kind": category, "subject": subject,
                     "basis": "assumption" if assumed else "author-declared", "claimIds": assumed}
            if steps:
                entry["usedAt"] = steps
            assumptions.append(entry)
    return assumptions, sorted({c["id"]: c for c in evidence}.values(), key=lambda c: c["id"])


def _mechanism_analyses(report, name):
    """Preserve the quantifier of a block and the binding/background scope of a support."""
    for field in ("minimalSupports", "minimalBlocks"):
        for index, item in enumerate(report.get(field, ())):
            if item["target"] != name:
                continue
            row = {k: item[k] for k in ("candidates", "quantifier", "scope", "backgroundRules", "complete",
                                       "sizeLimited", "maxSize", "baselineDisabled", "stop") if k in item}
            row.update(analysis=field, index=index,
                       sets=[{k: s[k] for k in ("caseId", "binding", "rules") if k in s} for s in item["sets"]])
            if field == "minimalBlocks":
                row["individuallyNecessary"] = [item["rules"][0] for item in row["sets"] if len(item["rules"]) == 1]
            yield row


def _single_report(model, package, engine, report, name):
    """Summarize an in-memory checked report, accounting explicitly for every initial case."""
    if dg(package).hex() != report["modelDigest"]:
        raise ValueError("dependency report model binding mismatch")
    kind, outcome = _result(model, report, name)
    is_invariant = kind in ("invariant", "lemma")
    verdict = outcome["verdict"]
    if is_invariant:
        declaration = report["invariants"][name]
        verdict = declaration.get("partStatus", declaration["status"])
    result = {"target": name, "kind": kind, "modelDigest": report["modelDigest"],
              "queryDigest": dg(bytes.fromhex(outcome["queryCbor"])).hex(),
              "verdict": verdict,
              "cases": []}
    if kind in ("query", "inevitable"):
        result["disabled"] = model.queries[name][1]
        result["quantifier"] = (outcome["quantifier"] if kind == "inevitable" else
                                ("each" if model.query_quantifiers[name] else "any"))
    if kind == "query":
        result["mechanismAnalyses"] = list(_mechanism_analyses(report, name))
    core, _, _, _, raw_claims = parse(package, 0)
    named = report.get("claims", [])
    explainer = _explain(model, engine, named)
    contexts = {key for c in named for key in c.get("when", {})}
    cases = {c["caseId"]: c for c in outcome.get("cases", ())}
    for start in engine.start:
        cid = dg(cbor(start))
        key = cid.hex()
        row = cases.get(key, {}) if "cases" in outcome else outcome
        verdict = row.get("verdict", "UNKNOWN")
        case = {"caseId": key, "status": verdict, "proof": None, "assumptions": [], "evidence": []}
        result["cases"].append(case)
        if is_invariant:
            case.update(violationVerdict=verdict, status={"YES": "FAIL", "NO": "PASS", "UNKNOWN": "UNKNOWN"}[verdict])
        if kind == "lemma" and "reason" in declaration and verdict == "NO" and "derivation" not in row:
            case.update(status="UNKNOWN", stop=declaration["reason"])
            continue
        if verdict == "UNKNOWN":
            case["stop"] = row.get("stop", outcome.get("coverageStop", outcome.get("stop", "not checked")))
            continue
        proof = case["proof"] = _proof(row, model, kind)
        applicable = set(applicable_claim_ids(core, raw_claims, start))
        claims = [c for c in named if c["id"] in applicable]
        if contexts:
            case["context"] = {slot: options[start[0][engine.slot_id[sid]]]
                               for slot, (sid, _, options) in model.slots.items() if slot in contexts}
        trace = None
        if proof["kind"] in ("witness", "counterexample", "cycle", "deadlock"):
            trace = _trace(model, package, engine, name, outcome, row, start, cid, explainer, applicable)
        entities = _participants(model, name, row, trace, explainer.labels)
        case["assumptions"], case["evidence"] = _attribute(proof, claims, trace, entities)
        case["evidenceScope"] = ("trace-premises" if trace is not None else
                                 "checked-rule-schemas" if "checkedRules" in proof else "structural")
    result["complete"] = all(c["status"] != "UNKNOWN" for c in result["cases"])
    return result


def dependency_report(model, package, engine, report, name):
    """A positive conjunction is checked as one violation query per conjunct."""
    parts = getattr(model, "invariant_parts", {}).get(name)
    if not parts:
        return _single_report(model, package, engine, report, name)
    children = [_single_report(model, package, engine, report, part) for part in parts]
    statuses = {d["verdict"] for d in children}
    result = {"target": name, "kind": "invariant", "modelDigest": report["modelDigest"],
              "verdict": "FAIL" if "FAIL" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "PASS",
              "parts": list(parts),
              "queryDigests": {d["target"]: d["queryDigest"] for d in children},
              "complete": all(d["complete"] for d in children), "cases": []}
    for rows in zip(*(child["cases"] for child in children)):
        statuses = {r["status"] for r in rows}
        status = "FAIL" if "FAIL" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "PASS"
        evidence = {claim["id"]: claim for row in rows for claim in row["evidence"]}
        components = {p: {k: r[k] for k in ("status", "proof", "stop", "evidenceScope") if k in r}
                      for p, r in zip(parts, rows)}
        result["cases"].append({
            "caseId": rows[0]["caseId"], "status": status, "parts": components,
            "context": next((r["context"] for r in rows if "context" in r), {}),
            "proof": None if status == "UNKNOWN" else {"kind": "conjunction", "parts": list(parts)},
            "assumptions": [dict(a, part=p) for p, r in zip(parts, rows) for a in r["assumptions"]],
            "evidence": [evidence[cid] for cid in sorted(evidence)]})
    return result


def _proof_lines(proof):
    yield proof["kind"]
    if "witnessRules" in proof:
        yield "trace: " + (" -> ".join(s["rule"] for s in proof["steps"]) or "(initial state)")
    for key, label in (("premises", "premises"), ("initialConditions", "initial"),
                       ("staticConditions", "static"), ("checkedRules", "checked rules"),
                       ("targetConditions", "target")):
        if proof.get(key):
            yield f"{label}: " + ", ".join(proof[key])
    if proof["kind"] == "derivation":
        for step in proof["steps"][:-1]:
            yield f"{step['name']} ({step['kind']}): {step['statement']}"
    if "equality" in proof:
        yield "equality: " + proof["equality"]
    if proof["kind"] == "unreachableChain":
        for step in proof["steps"]:
            yield "blocked: " + step["condition"]
    details = proof.get("details", proof)
    if "condition" in details:
        yield "condition: " + details["condition"]
    if "conditions" in details:
        yield "conflict: " + " & ".join(details["conditions"])
    if "upperBound" in details:
        yield f"upper bound: {details['upperBound']}"


def dependency_lines(name, item, views):
    """Render selected views without conflating trace usage with mechanism necessity."""
    views = {views} if isinstance(views, str) else set(views)
    yield f"{item['kind']} {name} [{item['verdict']}]"
    if "dependencies" in views and item.get("disabled"):
        yield "  disabled: " + ", ".join(item["disabled"])
    for case in item["cases"]:
        context = ", ".join(f"{k}={v}" for k, v in case.get("context", {}).items())
        yield f"  {case['caseId'][:12]} {case['status']}" + (f" ({context})" if context else "")
        if case["proof"] is None and "parts" not in case:
            yield "    no proof: " + case["stop"]
            continue
        if "dependencies" in views:
            for part, details in case.get("parts", {"proof": case}).items():
                if details["proof"] is None:
                    yield f"    {part}: no proof ({details['stop']})"
                    continue
                lines = _proof_lines(details["proof"])
                yield f"    {part}: {next(lines)}"
                for line in lines:
                    yield "    " + line
        if case.get("evidenceScope") == "checked-rule-schemas" and views.intersection(("assumptions", "evidence")):
            yield "    scope: checked rule declarations"
        if "assumptions" in views:
            for entry in case["assumptions"]:
                yield f"    {entry['kind']} {entry['subject']} [{entry['basis']}]"
            if not case["assumptions"]:
                yield "    no assumptions listed in this proof scope"
        if "evidence" in views:
            for claim in case["evidence"]:
                category, subject = _subject(claim)
                yield f"    {claim['source']} [{claim['kind']}] {claim['stance']} {category} {subject}"
            if not case["evidence"]:
                yield "    no matching scoped citations"
    if "dependencies" in views:
        for analysis in item.get("mechanismAnalyses", ()):
            yield f"  {analysis['analysis']} [{analysis['stop']}]: {len(analysis['sets'])} sets"
