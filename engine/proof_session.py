"""Stateless, digest-bound proof dialogue. No proposed declaration is an axiom."""

from copy import deepcopy
import json
from pathlib import Path
import re

from author import NAME, compile_file
from author_readouts import distinct_keys, object_fields
from molir import dg
from temporal_bindings import HISTORY_OPS

PROTOCOL = "molish.assist/1"
GROUPS = ("queries", "invariants", "theorems", "numericProperties", "properties", "inevitable", "refinements")
DECLARATION = re.compile(rf"(?:theorem|invariant|always|never|lemma) ({NAME})(?=[ (=])")


def _goal(report, name):
    for group in GROUPS:
        if name in report.get(group, {}):
            item = report[group][name]
            if group == "inevitable" and "analysisIndex" in item:
                item = report["mustReach"][item["analysisIndex"]]
            return group, item
    raise ValueError(f"unknown proof target {name}")


def _known(report):
    for group in ("theorems", "invariants", "numericProperties"):
        for name, item in report.get(group, {}).items():
            if item["status"] == "PASS":
                yield {"name": name, "group": group, "scope": item.get("scope", "declared-initial-states")}


def _pending(model, report, row, status):
    if "openWorld" in report:
        worlds = report["openWorld"]
        for impact in row.get("sensitivity", []):
            if impact["changedPairs"]:
                yield {"kind": "resolve-fact", **impact}
        if not worlds["complete"]:
            yield {"kind": "world-coverage", "evaluated": worlds["evaluated"], "total": worlds["total"]}
        unresolved = [i for i, v in enumerate(row.get("worldVerdicts", row.get("worldStatuses", ())))
                      if v == "UNKNOWN"]
        if unresolved:
            yield {"kind": "solve-worlds", "indices": unresolved}
        return
    if status != "UNKNOWN":
        return
    pending = [r for r in row.get("ruleChecks", ()) if r["status"] != "PASS"]
    for rule in pending:
        yield {"kind": "preserve", "rule": model.compiled_rules[rule["ruleId"]][0], **rule}
    if not pending:
        yield {"kind": "complete-proof", "stop": row.get("stop", row.get("reason", "no certificate")),
               "usage": row.get("stats", {}), "unresolvedCases": [
                   c["caseId"] for c in row.get("cases", ()) if c.get("verdict") == "UNKNOWN" and "caseId" in c]}


def describe(model, report, name):
    group, item = _goal(report, name)
    # State invariants are certified by excluding the violation, so keep the polarity explicit.
    decisive = item.get("decisivePart", name)
    row = report["invariants"][decisive].get("violation", item) if group == "invariants" else item
    status = item.get("status", item.get("verdict"))
    goal = {"name": name, "group": group}
    if group in ("queries", "inevitable", "invariants"):
        goal["conditions"] = [text for _, text in model.query_conditions[decisive]]
        goal["parameters"] = model.target_parameters.get(decisive, [])
        goal["disabled"] = model.queries[name][1] if name in model.queries else []
        if group == "invariants":
            goal.update(predicate="violation", part=decisive, parts=item.get("parts", [name]))
        elif group == "queries":
            goal["quantifier"] = "each" if model.query_quantifiers.get(name) else "any"
    goal.update({key: row[key] for key in ("operator", "fairness", "quantifier", "scope", "statement",
                                            "comparison", "expression") if key in row})
    result = {"protocol": PROTOCOL, "modelDigest": report["modelDigest"], "goal": goal, "status": status,
              "knownFacts": list(_known(report)), "openObligations": list(_pending(model, report, row, status))}
    if "queryCbor" in row:
        result["queryDigest"] = dg(bytes.fromhex(row["queryCbor"])).hex()
    if group == "queries" and "openWorld" not in report and not any(
            g[0] in HISTORY_OPS for g in model.queries[name][0][1]):
        result["proposalTemplate"] = {"protocol": PROTOCOL, "target": name, "modelDigest": report["modelDigest"],
                                      "queryDigest": result["queryDigest"], "declarations": []}
    if "derivation" in row:
        result["usedPremises"] = row["derivation"]["premises"]
    return result


def _checked_answer(model, report, name):
    result = describe(model, report, name)
    group, item = _goal(report, name)
    result["modelCbor"] = report["modelCbor"]
    result["answer"] = item
    if group == "invariants" and "parts" in item:
        result["parts"] = {n: report[group][n] for n in item["parts"]}
    if "openWorld" in report and "queryCbor" not in item:
        result["worlds"] = [{"index": w["index"], "modelCbor": w["report"]["modelCbor"],
                            "answer": _goal(w["report"], name)[1]} for w in report["openWorld"]["worlds"]]
    return result


def dialogue(model, package, engine, name, proposal=None, **options):
    from author_verify import verify_certificate
    from molish import check_queries
    report = check_queries(model, package, engine, **options)
    before = _checked_answer(model, report, name)
    if proposal is None:
        return before
    template = before.get("proposalTemplate")
    if not template:
        raise ValueError("lemma proposals require a concrete current-state reachability query")
    object_fields(proposal, template.keys())
    if any(proposal[key] != expected for key, expected in template.items() if key != "declarations"):
        raise ValueError("proposal protocol, target, model or query digest mismatch")
    declarations = proposal["declarations"]
    if not isinstance(declarations, list) or not 1 <= len(declarations) <= 32:
        raise ValueError("expected 1 to 32 proof declarations")
    staged = deepcopy(model)
    names = []
    for line in declarations:
        match = DECLARATION.match(line) if isinstance(line, str) and len(line) <= 8192 else None
        if not match or len(line.splitlines()) != 1 or line != line.strip() or "#" in line:
            raise ValueError("expected a single proof declaration (theorem, invariant, always, never or lemma)")
        staged.statement(line)
        names.append(match[1])
    staged_package, staged_engine = staged.package()
    if staged_package != package:
        raise ValueError("a proof proposal cannot modify the model")
    after = check_queries(staged, package, staged_engine, **options)
    checked = _checked_answer(staged, after, name)
    if checked["queryDigest"] != before["queryDigest"]:
        raise ValueError("a proof proposal cannot modify the goal")
    submissions = {}
    for proposed in names:
        group, item = _goal(after, proposed)
        if group not in ("theorems", "numericProperties", "invariants"):
            raise ValueError("expected an independently checkable declaration")
        for part in item.get("parts", [proposed]):
            entry = after[group][part]
            row = entry.get("violation", entry)
            verdict = verify_certificate(package, bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"]))[1]
            if entry["status"] == "PASS" and verdict != ("NO" if group == "invariants" else "YES"):
                raise ValueError("declaration status disagrees with its certificate")
            submissions[part] = entry
    accepted = all(item["status"] == "PASS" for item in submissions.values())
    result = checked if accepted else before
    result.update(accepted=accepted, submissions=submissions, previousStatus=before["status"])
    answer = result["answer"]
    if verify_certificate(package, bytes.fromhex(answer["queryCbor"]), bytes.fromhex(answer["resultCbor"]))[1] != result["status"]:
        raise ValueError("goal status disagrees with its certificate")
    return result


def add_assist_command(commands):
    assist = commands.add_parser("assist", help="inspect a proof goal or check a digest-bound JSON proposal")
    assist.add_argument("source", type=Path)
    assist.add_argument("target")
    assist.add_argument("--proposal", type=Path)
    assist.add_argument("--max-checks", type=int, default=100_000)
    assist.add_argument("--max-initials", type=int)
    assist.add_argument("--max-worlds", type=int, default=64)
    assist.add_argument("-o", "--output", type=Path)


def run_assist(args):
    from molish import protect_imports
    model, package, engine = compile_file(args.source)
    if args.output:
        protect_imports(model, args.source, args.output)
        for path in (args.source, args.proposal):
            if path and (path.resolve() == args.output.resolve() or args.output.exists() and path.samefile(args.output)):
                raise ValueError("output would overwrite a proof input")
    if args.proposal is None:
        proposal = None
    else:
        proposal = json.loads(args.proposal.read_bytes(), object_pairs_hook=distinct_keys)
        if not isinstance(proposal, dict):
            raise ValueError("expected a JSON proof proposal")
    result = dialogue(model, package, engine, args.target, proposal, max_checks=args.max_checks,
                      max_initials=args.max_initials, max_worlds=args.max_worlds)
    data = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(data + "\n", encoding="utf-8")
    else:
        print(data)
    if not result.get("accepted", True) or result["status"] == "FAIL":
        return 1
    incomplete = any(task["kind"] in ("world-coverage", "solve-worlds") for task in result["openObligations"])
    return 3 if result["status"] == "UNKNOWN" or incomplete else 0
