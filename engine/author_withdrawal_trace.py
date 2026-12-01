"""Withdraw citations on replayed witnesses using their already scoped claim IDs."""


def _attribution(references, claims, withdrawn):
    sources, assumptions = set(), set()
    for ref in references:
        claim = claims[ref["id"]]
        if claim["stance"] == "supports":
            (assumptions if claim["kind"] == "assumption" else sources).add(claim["source"])

    def support(omit):
        evidence = sorted(sources - omit)
        assumed = sorted(assumptions - omit)
        basis = ("cited" if evidence else "assumption" if assumed else
                 "missing" if sources or assumptions else "author-declared")
        return {"basis": basis, "sources": evidence, "assumptions": assumed}

    before, after = support(set()), support(withdrawn)
    return {"before": before, "after": after, "affected": before != after}


def witness_withdrawal(report, query, withdrawn_sources):
    """Audit cited rules and positive static premises of each stored positive witness.

    The caller supplies co-withdrawn source aliases. The original certificates
    and biology are unchanged. Other paths and independently recurring bindings
    are not searched by this read-only attribution.
    """
    if query not in report["queries"]:
        raise ValueError(f"unknown withdrawal query {query}")
    withdrawn = {withdrawn_sources} if isinstance(withdrawn_sources, str) else set(withdrawn_sources)
    if not withdrawn or not withdrawn <= report.get("sources", {}).keys():
        raise ValueError("withdrawal requires known source names")
    claims = {row["id"]: row for row in report.get("claims", [])}
    outcome = report["queries"][query]
    if "initialCases" in report:
        ids = [c["caseId"] for c in report["initialCases"]]
        witnesses = {c["caseId"]: c for c in outcome["cases"]}
    else:
        ids = [report["caseId"]]
        witnesses = {ids[0]: outcome}

    def static_premises(conditions, step, where):
        for condition in conditions:
            if condition["basis"] == "static table":
                yield {"step": step, "location": where, "fact": condition["test"],
                       **_attribution(condition.get("factClaims", []), claims, withdrawn)}

    results = []
    for cid in ids:
        witness = witnesses.get(cid, {})
        verdict = witness.get("verdict", "UNKNOWN")
        case = {"caseId": cid, "formalVerdict": verdict}
        results.append(case)
        if verdict != "YES":
            case["status"] = "no-positive-witness" if verdict == "NO" else "undetermined"
            continue
        if "goalConditions" not in witness:
            raise ValueError("witness withdrawal requires explanations for the selected query")
        premises = []
        for step, event in enumerate(witness["events"], 1):
            explanation = event["explanation"]
            premises.append({"step": step, "location": "event", "rule": event["rule"], "binding": event["binding"],
                             **_attribution(explanation["ruleClaims"], claims, withdrawn)})
            premises.extend(static_premises(explanation["conditions"], step, "precondition"))
        premises.extend(static_premises(witness["goalConditions"], len(witness["events"]), "goal"))
        case.update(status="audited", premises=premises, affected=any(p["affected"] for p in premises))
        history = [c for c in witness["goalConditions"] if "matchingSteps" in c]
        if history:
            case["history"] = [{"condition": c["test"], "matchingSteps": c["matchingSteps"],
                                **({"preStateSteps": c["preStateSteps"], "filterAttribution": "not-expanded"}
                                   if "preStateSteps" in c else {})}
                               for c in history]

    counts = {status: sum(c["status"] == status for c in results)
              for status in ("audited", "no-positive-witness", "undetermined")}
    return {"scope": "verified-witnesses", "status": "witness-attribution", "query": query,
            "complete": counts["undetermined"] == 0,
            "withdrawnSources": sorted(withdrawn), "modelDigest": report["modelDigest"],
            "formalVerdict": outcome["verdict"], "cases": results, "auditedWitnesses": counts["audited"],
            "affectedWitnesses": sum(c.get("affected", False) for c in results),
            "noPositiveWitness": counts["no-positive-witness"], "unknown": counts["undetermined"]}


def witness_withdrawal_lines(analysis):
    sources = ", ".join(analysis["withdrawnSources"])
    yield (f"withdraw {sources} from {analysis['query']}: rule or positive static premise support changed on "
           f"{analysis['affectedWitnesses']}/{analysis['auditedWitnesses']} replayed witnesses "
           f"({analysis['noPositiveWitness']} NO, {analysis['unknown']} unknown; "
           f"original model {analysis['formalVerdict']})")
    for case in analysis["cases"]:
        for premise in case.get("premises", []):
            if not premise["affected"]:
                continue
            label = premise["fact"] if "fact" in premise else premise["rule"] + "(" + ", ".join(premise["binding"]) + ")"
            remaining = premise["after"]
            refs = [*remaining["sources"], *(f"{s} [assumption]" for s in remaining["assumptions"])]
            yield (f"  {case['caseId']} step {premise['step']} {premise['location']} {label}: "
                   f"{premise['before']['basis']} -> {remaining['basis']}" + (f" ({', '.join(refs)})" if refs else ""))
