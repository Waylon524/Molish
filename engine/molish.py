"""Command-line entry point for the Molish author language."""

import argparse
import json
from functools import cache
from pathlib import Path
import sys

from author import CONTACT, compile_file, contact_condition
from author_symbols import read_symbols
from author_evidence import KINDS, ORIGINS, STANCES
from author_explain import WitnessExplanation, chain_text, conservation_text, key_conflict_text, print_explanation
from conservation import counter_disequality
from contact_projection import project_contacts
from finite03 import Engine, cbor
from molish04 import (CASE_VERSION, applicable_claim_ids, dg, pack, parse, replay_witness, verify_chain,
                      verify_closure, verify_conservation, verify_key_conflict, verify_unwritten)
from solver03 import RuleBindings, bounded

STOP = ("complete", "decisive", "initial limit", "state limit", "check limit", "case byte limit")
DEFAULT_BINDING_BUDGET = 1000


def endpoint_bindings(engine, plan, guards, state, parameters, labels, budget):
    matches = []
    checks = 0
    complete = True
    for _, binding in plan.candidates(state):
        if checks == budget:
            complete = False
            break
        checks += 1
        if engine.guards(state, guards, binding):
            matches.append({p: labels[i] for p, i in zip(parameters, binding)})
    return {"matches": matches, "complete": complete, "checks": checks}


def named_evidence(model, core, claims, labels):
    if not model.sources:
        return {}
    report = {}
    aliases = {row[0]: name for name, row in model.sources.items()}
    report["sources"] = {name: {"origin": ORIGINS[origin], "issuer": issuer, "record": record,
                                "version": version, "locator": locator,
                                **({"sha256": lock[1].hex()} if lock[0] else {})}
                         for name, (_, origin, issuer, record, version, locator, lock) in model.sources.items()}
    relations = {rid: key for key, (rid, _) in model.relations.items()} | {CONTACT: "bound"}
    slots = {sid: (name, values) for name, (sid, _, values) in model.slots.items()}
    records = {row[0]: row for row in core[0][3]}
    report["claims"] = []
    for cid, sid, eid, target, stance in claims:
        if sid not in aliases:
            continue
        tag, obj, *args = target
        if tag == 0:
            subject = {"entity": labels[obj]}
        elif tag == 1:
            subject = {"rule": model.compiled_rules[obj][0], "wireId": obj}
        else:
            subject = {"relation": relations[obj], "arguments": [labels[i] for i in args[0]]}
        _, kind, _, _, scope = records[eid]
        row = {"id": cid, "source": aliases[sid], "kind": KINDS[kind], "stance": STANCES[stance], "target": subject}
        if scope:
            row["when"] = {slots[slot][0]: slots[slot][1][value] for _, slot, value in scope}
        report["claims"].append(row)
    return report


def check_queries(model, package, engine, max_checks=100_000, *, contact_views=(), max_initials=None, explain=False,
                  binding_targets=(), binding_budget=DEFAULT_BINDING_BUDGET, closure_only=False):
    if not 1 <= max_checks < 2**32:
        raise ValueError("max-checks must be a positive 32-bit integer")
    if not (model.queries or model.invariants):
        raise ValueError("no query or invariant declared")
    if not 1 <= binding_budget < 2**32:
        raise ValueError("binding-budget must be a positive 32-bit integer")
    binding_targets = set(binding_targets)
    unknown = binding_targets.difference(model.queries, model.invariants)
    if unknown:
        raise ValueError(f"unknown bindings target {', '.join(sorted(unknown))}")
    if CONTACT not in engine.rels:
        targets = {name: target for name, (target, _) in model.queries.items()} | model.invariants
        for name, (_, guards) in targets.items():
            if any(g[0] in (2, 3, 8) and g[1] == CONTACT for g in guards):
                raise ValueError(f"{name}: undeclared occupancy; use 'use occupancy' with actors and sites")
    contact_views = set(contact_views)
    for name in sorted(contact_views):
        if name not in model.queries:
            raise ValueError(f"unknown contact-view query {name}")
        if CONTACT not in engine.rels:
            raise ValueError(f"{name}: contact view requires an occupancy relation")
        if not any(contact_condition(guard) for guard in model.queries[name][0][1]):
            raise ValueError(f"{name}: contact view requires a visible target condition")
    core, _, _, _, claims = parse(package, 0)
    decoded_core = parse(core, 0, 3) if binding_targets or model.sources else None
    binding_engine = Engine(decoded_core) if binding_targets else None
    core_digest = dg(core)
    model_digest = dg(package)
    symbols_digest, symbols = read_symbols(package)
    if symbols != model.symbols():
        raise ValueError("model and author name map disagree")
    labels = {i: name for name, (i, _) in model.entities.items()}
    initials = {dg(cbor(start)): start for start in engine.start}
    if max_initials is None:
        max_initials = len(initials)
    if not 1 <= max_initials < 2**32:
        raise ValueError("max-initials must be a positive 32-bit integer")

    field_owners = {f"{name}({member})": member for name, field in model.fields.items()
                    for member in model.groups[field.group][2]}
    field_defaults = {f"{name}({member})": field.values[0] for name, field in model.fields.items()
                      for member in model.groups[field.group][2]}
    markers = {rid: (name, label) for name, field in model.fields.items()
               for rid, label in zip(field.relations, field.values[1:])}
    dynamic = {model.relations[name][0]: name for name in model.dynamic_keys}

    evidence = named_evidence(model, decoded_core, claims, labels)
    context_slots = sorted({name for claim in evidence.get("claims", []) for name in claim.get("when", {})})
    claims_by_case = {}

    @cache
    def explainer():
        return WitnessExplanation(model, engine, labels, markers, evidence.get("claims", []))

    def frame(state, include_slots=True):
        contacts = {}
        relations = {name: [] for name in dynamic.values()}
        values = field_defaults.copy() if include_slots else {}
        if include_slots:
            for name, (slot, _, options) in model.slots.items():
                values[name] = options[state[0][engine.slot_id[slot]]]
        for rel, args in state[1]:
            if rel == CONTACT:
                actor, site = args
                contacts[labels[actor]] = labels[site]
            elif include_slots and rel in dynamic:
                relations[dynamic[rel]].append([labels[i] for i in args])
            elif include_slots:
                name, label = markers[rel]
                values[f"{name}({labels[args[0]]})"] = label
        result = {"contacts": contacts, "states": values}
        if dynamic and include_slots:
            result["relations"] = relations
        if model.counters and include_slots:
            result["counts"] = {name: state[2][engine.counter_id[c.id]] for name, c in model.counters.items()}
        return result

    def render(states, events, include_slots):
        named = []
        for rule, args, delta in events:
            label, terms = model.compiled_rules[rule]
            named.append({"rule": label, "binding": [labels[i] for i in engine.args(terms, args)], "delta": delta})
        return {"frames": [frame(state, include_slots) for state in states], "events": named}

    def solve(name, target, disabled, view_conditions=()):
        stats = {}
        quantifier = model.query_quantifiers.get(name, 0)
        limits = [max_initials, 1024, max_checks, 65536]
        forbid = model.forbidden(disabled)
        inner_query = pack(1, [core_digest, quantifier, target, forbid, limits], 3)
        query = pack(1, [model_digest, inner_query])
        decision = bounded(engine, quantifier, target, limits, forbid, stats=stats, compact=not closure_only)
        verdict, covered, stop, proofs = decision
        version = max((CASE_VERSION[kind] for _, kind, _ in proofs), default=4)
        inner_result = pack(2, [core_digest, dg(inner_query), *decision], 3 if version == 4 else version)
        result = pack(2, [model_digest, dg(query), inner_result], version)
        output = {"verdict": ("YES", "NO", "UNKNOWN")[verdict], "stop": STOP[stop],
                  "stats": stats, "disabled": disabled, "events": [], "frames": [frame(engine.start[0])],
                  "queryCbor": query.hex(), "resultCbor": result.hex()}
        cases = {}
        binding_plan = None
        for start, kind, _ in proofs:
            case_id = dg(cbor(start))
            if case_id not in initials or case_id in cases:
                raise ValueError("invalid initial case in result")
            row = {"caseId": case_id.hex(), "verdict": "YES" if kind == 0 else "NO"}
            if kind == 0:
                states, events, _, binding = replay_witness(package, query, result, case_id)
                row.update(render(states, events, True))
                if name in model.invariants and len(target[1]) == 1 and counter_disequality(engine, target[1][0]):
                    row["conservationViolation"] = explainer().conservation_violation(target[1][0], states, row["events"])
                if explain:
                    applicable = None
                    if context_slots:
                        if case_id not in claims_by_case:
                            claims_by_case[case_id] = applicable_claim_ids(decoded_core, claims, states[0])
                        row["applicableClaimIds"] = claims_by_case[case_id]
                        row["claimContext"] = {slot: row["frames"][0]["states"][slot] for slot in context_slots}
                        applicable = set(row["applicableClaimIds"])
                    explainer().annotate(row, states, events, target, binding, applicable)
                if binding:
                    row["targetBinding"] = dict(zip(model.target_parameters[name], (labels[i] for i in binding)))
                if name in binding_targets:
                    if binding_plan is None:
                        binding_plan = RuleBindings(binding_engine, *target)
                    endpoint = states[-1]
                    row["bindingsAtEnd"] = {
                        "caseId": case_id.hex(), "step": len(events), "stateDigest": dg(cbor(endpoint)).hex(),
                        **endpoint_bindings(binding_engine, binding_plan, target[1], endpoint,
                                            model.target_parameters[name], labels, binding_budget),
                    }
                if view_conditions:
                    view = project_contacts(package, query, result, case_id, events, render, view_conditions, binding)
                    if binding:
                        view["targetBinding"] = row["targetBinding"].copy()
                    row["projection"] = view
            else:
                if kind == 5:
                    index, rules = verify_conservation(package, query, result, case_id)
                    row["conservation"] = explainer().conservation(index, target[1][index], rules, start)
                elif kind == 4:
                    indices, relation, key, reason = verify_key_conflict(package, query, result, case_id)
                    texts = [next(text for guard, text in model.query_conditions[name] if guard == target[1][i])
                             for i in indices]
                    row["keyConflict"] = {"kind": reason, "relation": "bound" if relation == CONTACT else dynamic[relation],
                                          "keyPositions": [p + 1 for p in key], "conditionIndices": indices,
                                          "conditions": texts}
                elif kind == 3:
                    checked = verify_chain(package, query, result, case_id)
                    row["unreachableChain"] = explainer().chain(checked, start)
                elif kind == 2:
                    index = verify_unwritten(package, query, result, case_id)
                    condition = next(text for guard, text in model.query_conditions[name] if guard == target[1][index])
                    row["unwrittenCondition"] = {"index": index, "condition": condition}
                else:
                    row["closureSize"] = len(verify_closure(package, query, result, case_id))
                row.update(events=[], frames=[frame(start)])
            cases[case_id] = row

        complete = cases.keys() == initials.keys()
        outcomes = {row["verdict"] for row in cases.values()}
        decisive = "NO" if quantifier else "YES"
        opposite = "YES" if quantifier else "NO"
        verified = decisive if decisive in outcomes else opposite if complete else "UNKNOWN"
        if covered != complete or output["verdict"] != verified:
            raise ValueError("aggregate verdict disagrees with verified initial cases")
        selected = next((row for row in cases.values() if row["verdict"] == verified), None)
        if selected:
            output.update({k: v for k, v in selected.items() if k != "caseId"})
        if len(initials) > 1:
            output.update(quantifier="each" if quantifier else "any", allInitialsProved=complete,
                          cases=list(cases.values()))
            if selected:
                output["caseId"] = selected["caseId"]
        return output

    outputs = {name: solve(name, target, disabled, model.query_conditions[name] if name in contact_views else ())
               for name, (target, disabled) in model.queries.items()}

    def status(verdict, want):
        if verdict == "UNKNOWN":
            return "UNKNOWN"
        return "PASS" if verdict == want else "FAIL"

    invariants = {}
    for name, target in model.invariants.items():
        violation = solve(name, target, [])
        invariants[name] = {"status": status(violation["verdict"], "NO"), "violation": violation}
    expectations = {}
    for name, want in model.expectations.items():
        expected_verdict = "YES" if want == "reachable" else "NO"
        expectations[name] = {"expected": want, "status": status(outputs[name]["verdict"], expected_verdict)}
    report = {"model": model.name, "modelDigest": model_digest.hex(), "modelCbor": package.hex(),
            "symbolsDigest": symbols_digest.hex(),
            "entities": {name: kind for name, (_, kind) in model.entities.items()},
            "slots": {name: owner for name, (_, owner, _) in model.slots.items()} | field_owners,
            "diagnostics": model.diagnostics,
            "rules": {name: origin for name, (_, origin) in model.rules.items()}, "queries": outputs,
            "invariants": invariants, "expectations": expectations}
    if len(initials) == 1:
        report["caseId"] = next(iter(initials)).hex()
    else:
        report["initialCases"] = [{"caseId": cid.hex(), "frame": frame(start)} for cid, start in initials.items()]
    report.update(evidence)
    return report


def binding_detail(binding):
    return ", ".join(f"{name}={entity}" for name, entity in binding.items())


def negative_detail(outcome):
    if "conservation" in outcome:
        return conservation_text(outcome["conservation"])
    if "keyConflict" in outcome:
        return key_conflict_text(outcome["keyConflict"])
    if "unreachableChain" in outcome:
        return chain_text(outcome["unreachableChain"])
    if "unwrittenCondition" in outcome:
        condition = outcome["unwrittenCondition"]["condition"]
        return f"{condition} is initially false and no permitted rule can establish it"
    return f"verified closure of {outcome['closureSize']} states"


def print_endpoint_bindings(outcome):
    for case in outcome.get("cases", [outcome]):
        listing = case.get("bindingsAtEnd")
        if listing is None:
            continue
        status = "complete" if listing["complete"] else "partial, binding budget reached"
        print(f"  initial case {listing['caseId']}, step {listing['step']}, state {listing['stateDigest']}")
        print(f"  bindings {status} ({listing['checks']} checked, {len(listing['matches'])} found)")
        for binding in listing["matches"]:
            print("    " + (binding_detail(binding) or "(no parameters)"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    compile_cmd = commands.add_parser("compile", help="write a Molish 0.4 model containing MolIR")
    compile_cmd.add_argument("source", type=Path)
    compile_cmd.add_argument("-o", "--output", type=Path, required=True)
    symbols_cmd = commands.add_parser("symbols", help="verify and print a compiled model's author name map")
    symbols_cmd.add_argument("package", type=Path)
    check = commands.add_parser("check", help="verify queries, projections, invariants and expectations")
    check.add_argument("source", type=Path)
    check.add_argument("-o", "--output", type=Path, help="write JSON with model, query, result and frames")
    check.add_argument("--max-initials", type=int, help="maximum number of initial cases searched")
    check.add_argument("--max-checks", type=int, default=100_000)
    check.add_argument("--closure-only", action="store_true", help="use explicit closures for all negative proofs")
    check.add_argument("--explain", action="store_true", help="explain grounded conditions, unique keys and sources in verified witnesses")
    check.add_argument("--bindings", dest="binding_targets", metavar="TARGET", action="append", default=[],
                       help="list matching bindings at each verified witness endpoint for a query or invariant (repeatable)")
    check.add_argument("--binding-budget", type=int, default=DEFAULT_BINDING_BUDGET,
                       help="candidate checks per endpoint listing (default: %(default)s)")
    check.add_argument("--contacts", dest="contact_views", metavar="QUERY", action="append", default=[],
                       help="add a certified contact projection for this query (repeatable)")
    args = parser.parse_args()
    try:
        if args.command == "symbols":
            package = args.package.read_bytes()
            digest, symbols = read_symbols(package)
            print(json.dumps({"modelDigest": dg(package).hex(), "symbolsDigest": digest.hex(),
                              "symbols": symbols}, indent=2))
            return
        model, package, engine = compile_file(args.source)
        if args.output and args.source.resolve() == args.output.resolve():
            raise ValueError("output would overwrite the source")
        for message in model.diagnostics:
            print(f"warning: {message}", file=sys.stderr)
        if args.command == "compile":
            args.output.write_bytes(package)
        else:
            report = check_queries(model, package, engine, args.max_checks, contact_views=args.contact_views,
                                   max_initials=args.max_initials, explain=args.explain,
                                   binding_targets=args.binding_targets, binding_budget=args.binding_budget,
                                   closure_only=args.closure_only)
            if args.output:
                args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            for name, outcome in report["queries"].items():
                detail = outcome["stop"]
                if outcome["verdict"] == "YES":
                    detail = " → ".join(event["rule"] for event in outcome["events"]) or "initial state"
                    if "targetBinding" in outcome:
                        detail += ", " + binding_detail(outcome["targetBinding"])
                elif outcome["verdict"] == "NO":
                    detail = negative_detail(outcome)
                if "cases" in outcome:
                    detail += f", {outcome['quantifier']}, {len(outcome['cases'])}/{len(report['initialCases'])} cases proved"
                print(f"{name}: {outcome['verdict']} ({detail})")
                if name in args.binding_targets:
                    print_endpoint_bindings(outcome)
                if args.explain:
                    print_explanation(outcome)
                if "projection" in outcome:
                    goal = outcome["projection"]["goal"]
                    print(f"  contact view target: {' & '.join(goal['retained'])}")
                    if goal["omitted"]:
                        print(f"  checked only in full query: {' & '.join(goal['omitted'])}")
            for name, row in report["invariants"].items():
                bad = row["violation"]
                if row["status"] == "PASS":
                    detail = negative_detail(bad)
                elif row["status"] == "FAIL":
                    path = " → ".join(event["rule"] for event in bad["events"]) or "initial state"
                    detail = f"counterexample: {path}, final state {bad['frames'][-1]}"
                    if violation := bad.get("conservationViolation"):
                        where = f"step {violation['step']} ({violation['rule']})" if violation["step"] else "initial state"
                        detail += f", {violation['equality']} first fails at {where}, left minus right = {violation['difference']:+d}"
                    if "targetBinding" in bad:
                        detail += ", " + binding_detail(bad["targetBinding"])
                else:
                    detail = bad["stop"]
                if "cases" in bad:
                    detail += f", {len(bad['cases'])}/{len(report['initialCases'])} initial cases proved"
                print(f"invariant {name}: {row['status']} ({detail})")
                if name in args.binding_targets:
                    print_endpoint_bindings(bad)
                if args.explain:
                    print_explanation(bad)
            for name, row in report["expectations"].items():
                print(f"expect {row['expected']} {name}: {row['status']}")
            statuses = [row["status"] for group in ("invariants", "expectations") for row in report[group].values()]
            if "FAIL" in statuses:
                sys.exit(1)
            if "UNKNOWN" in statuses:
                sys.exit(3)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
