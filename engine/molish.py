"""Command-line entry point for the Molish author language."""

import argparse
import json
from dataclasses import replace
from functools import cache
from pathlib import Path
import sys

from author import CONTACT, compile_file, contact_condition, reads_occupancy, unique
from author_closure import closure_conditions
from author_compare import compare_queries, comparison_summary_lines
from author_symbols import read_symbols
from author_evidence import KINDS, ORIGINS, STANCES
from author_explain import (WitnessExplanation, capacity_bound_text, chain_text, conservation_text,
                            count_bound_text, history_explanation, key_conflict_text, print_explanation)
from author_observe import prepare_observation
from author_temporal import solve_temporal, verify_temporal
from conservation import counter_disequality
from contact_projection import project_contacts
from finite import Engine, cbor
from molir import (applicable_claim_ids, dg, pack, pack_state_query, parse, replay_witness, verify_capacity_bound,
                   verify_chain, verify_closure, verify_conservation, verify_count_bound, verify_derivation, verify_extended_case, verify_key_conflict,
                   verify_unwritten)
from molish_version import VERSION
from proof_context import ProofContext
from proof_strategies import add_properties, property_lines, strategy as proof_strategy, with_discoveries
from solver import RuleBindings, bounded
from temporal_bindings import HISTORY_OPS

STOP = ("complete", "decisive", "initial limit", "state limit", "check limit", "case byte limit")
DEFAULT_BINDING_BUDGET = 1000
DEFAULT_ANALYSIS_BUDGET = 100_000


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


def with_readouts(model, package, engine, path):
    from author_readouts import apply_readout_inputs, load_readouts
    return apply_readout_inputs(model, package, engine, load_readouts(path, model, engine))


def check_queries(model, package, engine, max_checks=100_000, *, max_worlds=64, obligations=(), **options):
    from open_world import MAX_WORLDS, check_worlds
    if type(max_worlds) is not int or not 1 <= max_worlds <= MAX_WORLDS:
        raise ValueError(f"max-worlds must be between 1 and {MAX_WORLDS}")
    if model.open_relations:
        report = check_worlds(model, package, dict(options, max_checks=max_checks), max_worlds, _check_concrete)
    else:
        report = _check_concrete(model, package, engine, max_checks, **options)
    targets = dict.fromkeys([*model.obligations, *obligations])
    if targets:
        from proof_session import describe
        report["obligations"] = {name: describe(model, report, name) for name in targets}
    return report


def check_subquery(model, package, engine, *args, **options):
    """A projected analysis asks only its own question, without rerunning top-level directives."""
    reduced = replace(model, obligations=[], directives=[], discoveries=[], properties={}, numeric_properties={},
                      mechanisms={}, refinements={}, invariant_parts={}, inevitable=[])
    return check_queries(reduced, package, engine, *args, **options)


def _check_concrete(model, package, engine, max_checks=100_000, *, contact_views=(), max_initials=None, explain=False,
                  binding_targets=(), binding_budget=DEFAULT_BINDING_BUDGET, closure_only=False, observations=(),
                  comparisons=(), all_initials=False, reachable_bindings=(), minimal_blocks=(),
                  analysis_budget=DEFAULT_ANALYSIS_BUDGET, block_max_size=None, compare_when=None,
                  readouts=None, withdrawals=(), thresholds=(), align_cycles=(), cycle_bindings=(),
                  cycle_anchor=None, cycle_length=None, minimal_supports=(), stories=(), observables=(),
                  entity_refs=None, eventual=(), static_relations=(), dependencies=(), assumptions=(), evidence=(),
                  discover=()):
    if not 1 <= max_checks < 2**32:
        raise ValueError("max-checks must be a positive 32-bit integer")
    if not (model.queries or model.invariants or model.theorems or static_relations or model.numeric_properties
            or model.properties or model.mechanisms or model.refinements or model.discoveries or discover):
        raise ValueError("no query or invariant declared")
    if not 1 <= binding_budget < 2**32:
        raise ValueError("binding-budget must be a positive 32-bit integer")
    if not 1 <= analysis_budget < 2**32:
        raise ValueError("analysis-budget must be a positive 32-bit integer")
    if block_max_size is not None and block_max_size < 0:
        raise ValueError("block-max-size must be nonnegative")
    readout_document = None
    if readouts is not None:
        model, package, engine, readout_document = with_readouts(model, package, engine, readouts)
    model, discovery = with_discoveries(model, engine, discover, max_checks)
    available = model.queries.keys() | model.invariants.keys() | model.theorems.keys()
    views = {}
    for view, name in model.directives:
        if name in available:  # optional analyses also run on reduced submodels
            views.setdefault(name, []).append(view)
    for view, targets in (("dependencies", dependencies), ("assumptions", assumptions), ("evidence", evidence)):
        for name in targets:
            if name not in available:
                raise ValueError(f"unknown dependency target {name}")
            if view not in views.setdefault(name, []):
                views[name].append(view)
    # A source-level AF declaration is never an existential query in the report.
    # Keep its underlying state predicate available only to the AF checker.
    property_model = model
    declared_af = [key for key in model.inevitable if key in model.queries]
    if declared_af:
        model = replace(model, queries={n: q for n, q in model.queries.items() if n not in declared_af},
                        inevitable=[])
        eventual = tuple(dict.fromkeys([*declared_af, *eventual]))
    align_cycles = tuple(align_cycles)
    if not align_cycles and (cycle_bindings or cycle_anchor is not None or cycle_length is not None):
        raise ValueError("cycle options require --align-cycle LEFT RIGHT")
    cycle_targets = set()
    for pair in align_cycles:
        if isinstance(pair, str) or len(pair) != 2 or any(name not in model.queries for name in pair):
            raise ValueError("--align-cycle requires two declared query names")
        cycle_targets.update(pair)
    trace_targets = set(cycle_targets)
    for request in stories:
        if isinstance(request, str) or len(request) != 2 or request[0] not in model.queries:
            raise ValueError("--story requires a declared query and a step number or goal")
        trace_targets.add(request[0])
    for request in observables:
        if (isinstance(request, str) or len(request) < 3 or
                request[0] not in model.queries and request[0] not in model.invariants):
            raise ValueError("--observable requires a trace target, a pattern query and its projection variables")
        trace_targets.add(request[0])
    comparisons, withdrawals = tuple(comparisons), tuple(withdrawals)
    witness_targets = set(views).intersection(model.queries.keys() | model.invariants.keys())
    for name in views:
        witness_targets.update(model.invariant_parts.get(name, ()))
    if withdrawals:
        from author_withdrawal import is_evidence_join
    for request in withdrawals:
        if isinstance(request, str) or len(request) != 2:
            raise ValueError("--withdraw-source requires a source and a query")
        source, name = request
        if name not in model.queries or source not in model.sources:
            raise ValueError(f"unknown source or query in --withdraw-source {source} {name}")
        if not is_evidence_join(model, name):
            witness_targets.add(name)
    binding_targets = set(binding_targets)
    unknown = binding_targets.difference(model.queries, model.invariants)
    if unknown:
        raise ValueError(f"unknown bindings target {', '.join(sorted(unknown))}")
    views_by_target = {}
    for request in observations:
        if isinstance(request, str) or len(request) < 2:
            raise ValueError("--observe requires a query or invariant and at least one fact name")
        target, *names = request
        if target not in model.queries and target not in model.invariants:
            raise ValueError(f"unknown observation target {target}")
        view = prepare_observation(model, names, has_occupancy=CONTACT in engine.rels)
        views_by_target.setdefault(target, []).append(view)
    if CONTACT not in engine.rels:
        targets = {name: target for name, (target, _) in property_model.queries.items()} | model.invariants
        for name, (_, guards) in targets.items():
            if any(reads_occupancy(g) for g in guards):
                raise ValueError(f"{name}: undeclared occupancy; use 'use occupancy' with actors and sites")
        for name, _, _, guards in model.scoped_expectations:
            if any(reads_occupancy(g) for g in guards):
                raise ValueError(f"{name}: undeclared occupancy in initial expectation")
    contact_views = set(contact_views)
    for name in sorted(contact_views):
        if name not in model.queries:
            raise ValueError(f"unknown contact-view query {name}")
        if CONTACT not in engine.rels:
            raise ValueError(f"{name}: contact view requires an occupancy relation")
        if not any(contact_condition(guard) for guard in model.queries[name][0][1]):
            raise ValueError(f"{name}: contact view requires a visible target condition")
    core, _, _, _, claims = parse(package, 0)
    binding_engine = Engine(core) if binding_targets or explain else None
    model_digest = dg(package)
    symbols_digest, symbols = read_symbols(package)
    if symbols != model.symbols():
        raise ValueError("model and author name map disagree")
    labels = {i: name for name, (i, _) in model.entities.items()}
    selected_facts = {}
    for name in sorted(set(static_relations)):
        if name not in model.relations or name in model.dynamic_keys:
            raise ValueError(f"--static-relation expects a declared static relation, got {name}")
        relation_id, _ = model.relations[name]
        selected_facts[name] = [[labels[i] for i in row]
                                for row in sorted(engine.static_by_relation.get(relation_id, ()))]
    initials = {dg(cbor(start)): start for start in engine.start}
    scopes = []
    required_through = {name: len(initials) for name in witness_targets | trace_targets if len(initials) > 1}
    for pair in comparisons:
        if isinstance(pair, str) or len(pair) != 2:
            raise ValueError("--compare requires a baseline query and an intervention query")
    comparison_ids = None
    if compare_when is not None:
        if not comparisons:
            raise ValueError("--compare-when requires --compare BASE INTERVENTION")
        comparison_ids = set(model.initial_case_ids(engine, compare_when))
        if not comparison_ids:
            raise ValueError("--compare-when matches no initial case")
        last_selected = max(i for i, cid in enumerate(initials, 1) if cid.hex() in comparison_ids)
        for baseline, intervention in comparisons:
            for name in (baseline, intervention):
                required_through[name] = max(required_through.get(name, 0), last_selected)
    for name, want, source, guards in model.scoped_expectations:
        matches = []
        for number, (case_id, start) in enumerate(initials.items(), 1):
            if engine.guards(start, guards, ()):
                matches.append(case_id.hex())
                required_through[name] = max(required_through.get(name, 0), number)
        scopes.append((name, want, source, matches))
    if max_initials is None:
        max_initials = len(initials)
    if not 1 <= max_initials < 2**32:
        raise ValueError("max-initials must be a positive 32-bit integer")

    field_owners = {f"{name}({member})": member for name, field in model.fields.items()
                    for member in model.groups[field.group][2]}
    field_defaults = {f"{name}({member})": field.values[0] for name, field in model.fields.items()
                      for member in model.groups[field.group][2]}
    markers = {rid: (name, label) for name, field in model.fields.items()
               for rid, label in zip(field.relations, field.values[1:] or field.values)}
    dynamic = {model.relations[name][0]: name for name in model.dynamic_keys}

    evidence = named_evidence(model, core, claims, labels)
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

    context = ProofContext(engine)
    theorems = {}
    if model.theorems:
        from induction import prove_theorem
        for name, record in model.theorems.items():
            theorems[name] = prove_theorem(package, engine, record, max_checks=max_checks)
            context.theorem(name, record, theorems[name])

    def solve(name, target, disabled, view_conditions=(), *, check_limit=max_checks, required_initials=0):
        stats = {}
        quantifier = model.query_quantifiers.get(name, 0)
        limits = [max_initials, 1024, check_limit, 65536]
        forbid = model.forbidden(disabled)
        biological_target = [target[0], [g for g in target[1] if g[0] not in HISTORY_OPS]]
        temporal = len(biological_target[1]) != len(target[1])
        conditions = model.query_conditions[name]
        case_engine = binding_engine
        if temporal:
            conditions = [(model.wire_guard(g), text) for g, text in conditions]
            target = [target[0], unique([g for g, _ in conditions])]
            _, query, result, decision = solve_temporal(package, quantifier, target, forbid, limits, stats=stats,
                                                       all_initials=all_initials, compact=not closure_only,
                                                       required_initials=required_initials)
            case_engine, verified_cases = verify_temporal(package, query, result)
        else:
            query = pack_state_query(model_digest, quantifier, target, forbid, limits)
            strategy = None if closure_only else proof_strategy(context, target, forbid, model.lemma_premises.get(name))
            decision = bounded(engine, quantifier, target, limits, forbid, stats=stats, compact=not closure_only,
                               local_case=strategy, all_initials=all_initials, required_initials=required_initials)
            result = pack(2, [model_digest, dg(query), *decision])
        verdict, covered, stop, proofs = decision
        output = {"verdict": ("YES", "NO", "UNKNOWN")[verdict], "stop": STOP[stop],
                  "stats": stats, "disabled": disabled, "events": [], "frames": [frame(engine.start[0])],
                  "queryCbor": query.hex(), "resultCbor": result.hex()}
        cases = {}
        binding_plan = None
        for start, kind, proof in proofs:
            case_id = dg(cbor(start))
            if case_id not in initials or case_id in cases:
                raise ValueError("invalid initial case in result")
            row = {"caseId": case_id.hex(), "verdict": "YES" if kind == 0 else "NO"}
            if temporal:
                checked_kind, checked = verified_cases[case_id]
                if checked_kind != kind:
                    raise ValueError("temporal case kind disagrees with verification")
            if kind == 0:
                if temporal:
                    history_states, events, _, binding = checked
                    states = [case_engine.biological(state) for state in history_states]
                    endpoint = history_states[-1]
                else:
                    states, events, _, binding = replay_witness(package, query, result, case_id)
                    endpoint = states[-1]
                row.update(render(states, events, True))
                if name in views_by_target:
                    row["observations"] = [view(row) for view in views_by_target[name]]
                if name in model.invariants and len(target[1]) == 1 and counter_disequality(engine, target[1][0]):
                    row["conservationViolation"] = explainer().conservation_violation(target[1][0], states, row["events"])
                if explain or name in witness_targets:
                    applicable = None
                    if context_slots:
                        if case_id not in claims_by_case:
                            claims_by_case[case_id] = applicable_claim_ids(core, claims, states[0])
                        row["applicableClaimIds"] = claims_by_case[case_id]
                        row["claimContext"] = {slot: row["frames"][0]["states"][slot] for slot in context_slots}
                        applicable = set(row["applicableClaimIds"])
                    explainer().annotate(row, states, events, biological_target, binding, applicable)
                    if temporal:
                        row["goalConditions"].extend(history_explanation(conditions, events, history_states, case_engine, binding))
                if binding:
                    row["targetBinding"] = dict(zip(model.target_parameters[name], (labels[i] for i in binding)))
                if name in binding_targets:
                    if binding_plan is None:
                        binding_plan = RuleBindings(case_engine, *target)
                    row["bindingsAtEnd"] = {
                        "caseId": case_id.hex(), "step": len(events), "stateDigest": dg(cbor(states[-1])).hex(),
                        **endpoint_bindings(case_engine, binding_plan, target[1], endpoint,
                                            model.target_parameters[name], labels, binding_budget),
                    }
                    if temporal:
                        row["bindingsAtEnd"]["historyStateDigest"] = dg(cbor(endpoint)).hex()
                if view_conditions:
                    view = project_contacts(package, query, result, case_id, events, render, view_conditions, binding)
                    if binding:
                        view["targetBinding"] = row["targetBinding"].copy()
                    row["projection"] = view
            else:
                if kind in (10, 11, 12):
                    checked = verify_extended_case(package, query, result, case_id)
                    row["populationProof" if kind == 12 else "numericProof"] = checked
                elif kind == 9:
                    steps = verify_derivation(package, query, result, case_id)
                    row["derivation"] = context.explain(model, start, proof, steps, target, conditions, explainer().linear_text)
                elif kind == 8:
                    checked = verify_capacity_bound(package, query, result, case_id)
                    guard = target[1][checked[0]]
                    condition = next(text for test, text in conditions if test == guard)
                    row["capacityBound"] = explainer().capacity_bound(checked, guard, condition, start)
                elif kind == 7:
                    index, bound, excluded = verify_count_bound(package, query, result, case_id)
                    guard = target[1][index]
                    condition = next(text for test, text in conditions if test == guard)
                    row["countBound"] = {
                        "conditionIndex": index, "condition": condition,
                        "populationSize": len(engine.sort[guard[1]]), "upperBound": bound,
                        "excludedMembers": [{"member": labels[member], "predicateIndex": predicate,
                                             "steps": explainer().chain_steps(steps, start)}
                                            for member, predicate, steps in excluded],
                    }
                elif kind == 6:
                    subject_group = next(group for group, (sort, _, _) in model.groups.items()
                                         if sort == checked["subjectSort"])
                    row["localProof"] = {
                        "subjectType": subject_group, "closureSize": checked["closureSize"],
                        "slices": [{"subject": labels[part["subject"]],
                                    "binding": dict(zip(model.target_parameters[name],
                                                        (labels[i] for i in part["binding"]))),
                                    "states": part["states"]} for part in checked["slices"]],
                    }
                elif kind == 5:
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
                    closure = checked if temporal else verify_closure(package, query, result, case_id)
                    row["closureSize"] = len(closure)
                    if explain:
                        origin = case_engine.initial(initials[case_id]) if temporal else start
                        view = closure_conditions(case_engine, origin, closure, forbid, target[0],
                                                  conditions, model.target_parameters[name],
                                                  labels, binding_budget)
                        if view is not None:
                            if temporal:
                                view["unit"] = "history-" + view["unit"]
                            row["closureConditions"] = view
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
        if all_initials or required_initials:
            output["coverageStop"] = STOP[stats.pop("coverageStop")]
        if len(initials) > 1 or all_initials:
            if all_initials:
                for case_id, usage in zip(initials, stats.pop("initialUsage")):
                    if case_id not in cases:
                        cases[case_id] = {"caseId": case_id.hex(), "verdict": "UNKNOWN", "stop": output["coverageStop"]}
                    cases[case_id]["usage"] = usage
            output.update(quantifier="each" if quantifier else "any", allInitialsProved=complete,
                          cases=list(cases.values()))
            if selected:
                output["caseId"] = selected["caseId"]
        return output

    def status(verdict, want):
        if verdict == "UNKNOWN":
            return "UNKNOWN"
        return "PASS" if verdict == want else "FAIL"

    invariants = {}
    grouped = {part for group in model.invariant_parts.values() for part in group}
    for name, target in model.invariants.items():
        violation = solve(name, target, [], required_initials=required_through.get(name, 0))
        invariants[name] = {"status": status(violation["verdict"], "NO"), "violation": violation}
        if name in model.lemma_premises:
            entry = invariants[name]
            entry["using"] = list(model.lemma_premises[name])
            if entry["status"] == "PASS" and not closure_only:
                # An unrelated closure is useful diagnostic evidence, but does
                # not discharge an explicitly requested linear derivation.
                if not all("derivation" in c for c in violation.get("cases", [violation])):
                    entry.update(status="UNKNOWN", reason="no linear proof from the listed premises")
        if name not in grouped:
            context.invariant(name, target, invariants[name])

    for name, parts in model.invariant_parts.items():
        if name not in invariants:
            continue
        group = invariants[name]
        group.update(parts=parts, partStatus=group["status"])
        for status_name in ("FAIL", "UNKNOWN"):
            failing = next((part for part in parts if invariants[part]["status"] == status_name), None)
            if failing:
                group.update(status=status_name, decisivePart=failing)
                break

    outputs = {name: solve(name, target, disabled, model.query_conditions[name] if name in contact_views else (),
                           required_initials=required_through.get(name, 0))
               for name, (target, disabled) in model.queries.items()}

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
    if theorems:
        report["theorems"] = theorems
    add_properties(property_model, package, engine, report, discovery, max_checks, max_initials, explainer)
    if selected_facts:
        report["staticRelations"] = selected_facts
    if len(initials) == 1:
        report["caseId"] = next(iter(initials)).hex()
    if len(initials) > 1 or all_initials:
        report["initialCases"] = [{"caseId": cid.hex(), "frame": frame(start)} for cid, start in initials.items()]
    if scopes:
        report["scopedExpectations"] = []
        case_verdicts = {}
        for name, want, source, matches in scopes:
            outcome = outputs[name]
            if name not in case_verdicts:
                if "cases" in outcome:
                    case_verdicts[name] = {case["caseId"]: case["verdict"] for case in outcome["cases"]}
                else:
                    case_verdicts[name] = {report["caseId"]: outcome["verdict"]}
            expected = "YES" if want == "reachable" else "NO"
            cases = []
            for case_id in matches:
                verdict = case_verdicts[name].get(case_id, "UNKNOWN")
                case = {"caseId": case_id, "verdict": verdict, "status": status(verdict, expected)}
                if verdict == "UNKNOWN":
                    case["stop"] = outcome["coverageStop"]
                cases.append(case)
            statuses = {case["status"] for case in cases}
            result = "FAIL" if not cases or "FAIL" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "PASS"
            row = {"query": name, "expected": want, "whenInitial": source, "status": result, "cases": cases}
            if not cases:
                row["reason"] = "no matching initial case"
            report["scopedExpectations"].append(row)
    report.update(evidence)
    if readout_document is not None:
        report["readouts"] = readout_document["readouts"]
        if "sourceGroups" in readout_document:
            report["sourceGroups"] = readout_document["sourceGroups"]
        if "inputReport" in readout_document:
            report["quantitativeInputs"] = readout_document["inputReport"]
    if entity_refs is not None:
        from author_entity_refs import load_entity_refs
        report["entityRefs"] = load_entity_refs(entity_refs, model, package)
    if minimal_supports:
        from author_minimal_supports import minimal_supports as supports
        report["minimalSupports"] = [
            supports(model, package, engine, request, budget=analysis_budget, max_checks=max_checks,
                     max_initials=max_initials, closure_only=closure_only) for request in minimal_supports]
    if stories:
        from author_story import event_story
        report["stories"] = [event_story(model, package, report, request, budget=analysis_budget) for request in stories]
    if observables:
        from author_observable import observable_counts
        report["observables"] = [observable_counts(model, package, engine, report, request, budget=analysis_budget)
                                 for request in observables]
    if eventual:
        from author_eventual import must_reach
        report["mustReach"] = [must_reach(property_model, package, engine, name, budget=analysis_budget, max_checks=max_checks,
                                          max_initials=max_initials) for name in eventual]
        if declared_af:
            report["inevitable"] = {item["target"]: {"verdict": item["verdict"], "analysisIndex": i}
                                    for i, item in enumerate(report["mustReach"]) if item["target"] in declared_af}
    if thresholds:
        from author_threshold import minimum_threshold
        report["thresholds"] = [
            minimum_threshold(model, package, engine, request, budget=analysis_budget, max_checks=max_checks,
                              max_initials=max_initials, closure_only=closure_only) for request in thresholds]
    if align_cycles:
        from author_cycle import align_cycles as align
        report["cycleAlignments"] = [
            align(model, report, left, right, bindings=cycle_bindings, anchor=cycle_anchor,
                  length=cycle_length, budget=analysis_budget) for left, right in align_cycles]
    for pair in comparisons:
        report.setdefault("comparisons", []).append(
            compare_queries(model, report, *pair, scope=compare_when, case_ids=comparison_ids))
    if withdrawals:
        from author_withdrawal import withdraw_source
        report["sourceWithdrawals"] = []
        for request in withdrawals:
            analysis = withdraw_source(model, package, engine, report, *request, max_checks=max_checks,
                                       max_initials=max_initials, budget=analysis_budget,
                                       source_groups=report.get("sourceGroups", ()))
            if analysis["status"] == "unsupported-target":
                from author_withdrawal_trace import witness_withdrawal
                trace = witness_withdrawal(report, request[1], analysis["withdrawnSources"])
                if "sourceGroups" in analysis:
                    trace["sourceGroups"] = analysis["sourceGroups"]
                analysis = {**trace, "source": request[0]}
            if readout_document is not None:
                from author_readouts import withdrawn_readouts
                analysis["readouts"] = withdrawn_readouts(report["readouts"], analysis["withdrawnSources"], request[1])
                if "quantitativeInputs" in report:
                    from author_readouts import affected_inputs
                    affected = affected_inputs(readout_document, analysis["withdrawnSources"], request[1])
                    analysis["affectedInputs"] = affected
                    if affected:
                        analysis["inputEvidenceStatus"] = "requires-reassessment"
            report["sourceWithdrawals"].append(analysis)
    if reachable_bindings:
        from author_reachable_bindings import reachable_bindings as analyze_bindings
        report["reachableBindings"] = [
            analyze_bindings(model, package, engine, request, budget=analysis_budget, max_checks=max_checks,
                             max_initials=max_initials, closure_only=closure_only)
            for request in reachable_bindings]
    if minimal_blocks:
        from author_minimal_blocks import minimal_blocks as analyze_blocks

        def solve_subset(name, disabled, remaining_checks):
            outcome = solve(name, model.queries[name][0], disabled, check_limit=min(remaining_checks, max_checks))
            if len(initials) == 1:
                outcome["caseId"] = next(iter(initials)).hex()
            return outcome

        report["minimalBlocks"] = []
        for request in minimal_blocks:
            if isinstance(request, str) or len(request) < 2:
                raise ValueError("--minimal-blocks requires a query and at least one candidate rule")
            report["minimalBlocks"].append(analyze_blocks(model, request[0], request[1:], solve_subset,
                                                         max_size=block_max_size, budget=analysis_budget))
    if views:
        from author_dependencies import dependency_report
        report["dependencies"] = {name: dependency_report(property_model, package, engine, report, name)
                                  for name in views}
        report["dependencyViews"] = views
    return report


def binding_detail(binding):
    return ", ".join(f"{name}={entity}" for name, entity in binding.items())


def print_initial_contexts(initials):
    """Print initial facts that distinguish rows once, then reuse their case numbers."""
    facts = [{(kind, name): value for kind, table in case["frame"].items() for name, value in table.items()}
             for case in initials]
    keys = sorted(set().union(*(state.keys() for state in facts)))
    varying = [k for k in keys if any(state.get(k) != facts[0].get(k) for state in facts[1:])]
    numbers = {}
    for number, (case, state) in enumerate(zip(initials, facts), 1):
        numbers[case["caseId"]] = number
        parts = []
        for kind, name in varying:
            value = state.get((kind, name), "(none)")
            if kind == "relations":
                value = json.dumps(value, separators=(",", ":"))
            label = f"bound({name})" if kind == "contacts" else name
            parts.append(f"{label}={value}")
        context = ", ".join(parts)
        print(f"initial #{number} {case['caseId']}" + (f"  {context}" if context else ""))
    return numbers


def print_case_coverage(outcome, numbers, *, invariant=False):
    for case in outcome["cases"]:
        verdict = case["verdict"]
        if invariant:
            verdict = {"YES": "FAIL (violation YES)", "NO": "PASS (violation NO)", "UNKNOWN": "UNKNOWN"}[verdict]
        stop = f", {case['stop']}" if "stop" in case else ""
        usage = case["usage"]
        print(f"  initial #{numbers[case['caseId']]}  {verdict}{stop}  "
              f"({usage['states']} states, {usage['checks']} checks, {usage['caseBytes']} B case)")


def print_comparison(comparison):
    before, after = comparison["verdicts"]
    restrictions = ", ".join(comparison["added"])
    print(f"compare {comparison['baseline']} → {comparison['intervention']} "
          f"({comparison['quantifier']}, {before} → {after}, added: {restrictions})")
    for line in comparison_summary_lines(comparison):
        print(line)
    for case in comparison["cases"]:
        before, after = case["verdicts"]
        print(f"  initial case {case['caseId']}: {before} → {after} ({case['outcome']})")
        if "bindings" in case:
            bindings = [binding_detail(binding) if binding is not None else "—" for binding in case["bindings"]]
            print(f"    target bindings: {bindings[0]} → {bindings[1]}")


def negative_detail(outcome):
    if "populationProof" in outcome:
        info = outcome["populationProof"]
        return f"verified {info['states']} symmetry classes of states for {info['populationSize']} members"
    if "numericProof" in outcome:
        info = outcome["numericProof"]
        if info["kind"] == "phase":
            return f"induction over {len(info['phaseValues'])} controller states"
        return f"residue {info['initialResidue']} excludes {info['targetResidue']} modulo {info['modulus']}"
    if "derivation" in outcome:
        info = outcome["derivation"]
        reasons = ", ".join(info["premises"])
        bounds = ", ".join(s["statement"] for s in info["steps"][:-1])
        return f"linear contradiction using {reasons}: {bounds}"
    if "capacityBound" in outcome:
        return capacity_bound_text(outcome["capacityBound"])
    if "countBound" in outcome:
        return count_bound_text(outcome["countBound"])
    if "localProof" in outcome:
        proof = outcome["localProof"]
        return (f"verified local proof for {len(proof['slices'])} {proof['subjectType']} "
                f"subject(s), {proof['closureSize']} projected states")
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


def print_observations(outcome):
    for case in outcome.get("cases", [outcome]):
        if "observations" not in case:
            continue
        if "cases" in outcome:
            print(f"  initial case {case['caseId']}")
        for view in case["observations"]:
            print(f"  observe {', '.join(view['selectors'])} ({len(view['steps'])} changing steps)")
            for event in view["steps"]:
                binding = binding_detail(event.get("binding", {}))
                rule = event["rule"] + (f"({binding})" if binding else "")
                print(f"    step {event['step']} {rule}")
                for change in event["changes"]:
                    fact = change["name"]
                    if "arguments" in change:
                        fact += "(" + ", ".join(change["arguments"]) + ")"
                    print(f"      {fact}: {change['before']} → {change['after']}")


def check_exit_code(report, *, all_initials=False, compare_when=None):
    if "openWorld" in report:
        scope = report["openWorld"]
        codes = {w["exitCode"] for w in scope["worlds"]}
        if 1 in codes:
            return 1
        incomplete = (not scope["complete"] or 3 in codes or
                      any(not q["complete"] for q in report["queries"].values()))
        return 3 if incomplete else 0
    statuses = [row["status"] for group in ("invariants", "expectations") for row in report[group].values()]
    statuses.extend(row["status"] for row in report.get("scopedExpectations", []))
    for group in ("theorems", "numericProperties", "refinements"):
        statuses.extend(row["status"] for row in report.get(group, {}).values())
    if "FAIL" in statuses:
        return 1
    if (not report.get("discovery", {}).get("complete", True)
            or any(item["verdict"] == "UNKNOWN" for item in report.get("properties", {}).values())):
        return 3
    analyses = ("reachableBindings", "minimalBlocks", "thresholds", "cycleAlignments", "sourceWithdrawals",
                "mustReach", "minimalSupports", "observables", "stories")
    if "UNKNOWN" in statuses or any(not row["complete"] for key in analyses for row in report.get(key, [])):
        return 3
    if compare_when and any(not comparison["summary"]["complete"] for comparison in report["comparisons"]):
        return 3
    if all_initials:
        outcomes = list(report["queries"].values()) + [row["violation"] for row in report["invariants"].values()]
        if any(not row["allInitialsProved"] for row in outcomes):
            return 3
    return 0


def add_check_options(check):
    for view, detail in (("dependencies", "checked premises"), ("assumptions", "model assumptions"),
                         ("evidence", "scoped scientific evidence")):
        check.add_argument("--" + view, action="append", metavar="TARGET", default=[],
                           help=f"show {detail} per initial case (repeatable)")
    check.add_argument("--minimal-supports", metavar="NAME", nargs="+", action="append", default=[],
                       help="find minimal sufficient candidate rule sets: QUERY RULE [RULE ...]")
    check.add_argument("--story", dest="stories", metavar=("QUERY", "STEP"), nargs=2, action="append", default=[],
                       help="replay a reduced witness for one event step or the full query goal")
    check.add_argument("--observable", dest="observables", metavar="NAME", nargs="+", action="append", default=[],
                       help="count distinct pattern bindings along a witness: TRACE PATTERN VARIABLE [VARIABLE ...]")
    check.add_argument("--must-reach", dest="eventual", metavar="QUERY", action="append", default=[],
                       help="check eventual satisfaction on every maximal execution, without fairness")
    check.add_argument("--obligations", action="append", default=[], metavar="TARGET",
                       help="show the checked context and unresolved obligations as JSON")
    check.add_argument("--discover", action="append", default=[], choices=("conservation", "invariants", "dependencies"),
                       help="infer and check candidate laws or list rule dependencies")
    check.add_argument("--max-worlds", type=int, default=64,
                       help="maximum open-world completions (1 to 4096, default 64)")
    check.add_argument("--max-initials", type=int, help="maximum number of initial cases searched")
    check.add_argument("--all-initials", action="store_true",
                       help="continue after a decisive case and list every initial verdict under one shared budget")
    check.add_argument("--max-checks", type=int, default=100_000)
    check.add_argument("--closure-only", action="store_true", help="use explicit closures for all negative proofs")
    check.add_argument("--explain", action="store_true", help="explain verified witnesses and condition combinations in negative closures")
    check.add_argument("--bindings", dest="binding_targets", metavar="TARGET", action="append", default=[],
                       help="list matching bindings at each verified witness endpoint for a query or invariant (repeatable)")
    check.add_argument("--binding-budget", type=int, default=DEFAULT_BINDING_BUDGET,
                       help="binding checks per endpoint, or per closure view for transitions and targets separately (default: %(default)s)")
    check.add_argument("--reachable-bindings", metavar="NAME", nargs="+", action="append", default=[],
                       help="check bindings across reachable states: TARGET [VARIABLE ...] (repeatable)")
    check.add_argument("--minimal-blocks", metavar="NAME", nargs="+", action="append", default=[],
                       help="find inclusion-minimal blocking sets: QUERY RULE [RULE ...] (repeatable)")
    check.add_argument("--analysis-budget", type=int, default=DEFAULT_ANALYSIS_BUDGET,
                       help="total enumeration and search checks per analysis request (default: %(default)s)")
    check.add_argument("--block-max-size", type=int, help="largest candidate subset to consider for --minimal-blocks")
    check.add_argument("--contacts", dest="contact_views", metavar="QUERY", action="append", default=[],
                       help="add a certified contact projection for this query (repeatable)")
    check.add_argument("--static-relation", dest="static_relations", metavar="NAME", action="append", default=[],
                       help="export all named tuples of a declared static relation once per report (repeatable)")
    check.add_argument("--observe", dest="observations", metavar="NAME", nargs="+", action="append", default=[],
                       help="show changes to selected facts in a verified witness: TARGET FACT [FACT ...] (repeatable)")
    check.add_argument("--compare", dest="comparisons", metavar=("BASE", "INTERVENTION"), nargs=2,
                       action="append", default=[], help="compare the same goal under added restrictions (repeatable)")
    check.add_argument("--compare-when", metavar="INITIAL_CONDITION",
                       help="check and summarize comparisons within matching initial cases")
    check.add_argument("--threshold", dest="thresholds", metavar="ARG", nargs="+", action="append", default=[],
                       help="find first reachable tolerance: ZERO_QUERY ONE_TICK_QUERY MAX_TICKS [STEP]")
    check.add_argument("--align-cycle", dest="align_cycles", metavar=("LEFT", "RIGHT"), nargs=2, action="append",
                       default=[], help="compare cyclic order on two verified witnesses (repeatable)")
    check.add_argument("--cycle-bindings", metavar="PARAM", nargs="+", default=[],
                       help="read the ordered target parameters instead of the witness events")
    check.add_argument("--cycle-anchor", metavar=("LEFT_POSITION", "RIGHT_POSITION"), type=int, nargs=2,
                       help="fix the observed starting positions on both cycles (one-based)")
    check.add_argument("--cycle-length", type=int, metavar="K", help="compare K consecutive positions")
    check.add_argument("--withdraw-source", dest="withdrawals", metavar=("SOURCE", "QUERY"), nargs=2,
                       action="append", default=[], help="recheck evidence for a query after withdrawing a source (repeatable)")


def protect_imports(model, source, output):
    if output is not None and any(output.resolve() == source.resolve().parent / name
                                  for name in model.import_digests):
        raise ValueError("output would overwrite an imported module")


def main():
    from author_verify import add_verify_command, check_files, verify_artifact
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Molish {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)
    add_verify_command(commands)
    from proof_session import add_assist_command, run_assist
    add_assist_command(commands)
    compile_cmd = commands.add_parser("compile", help="write a compiled MolIR model or open model family")
    compile_cmd.add_argument("source", type=Path)
    compile_cmd.add_argument("-o", "--output", type=Path, required=True)
    compile_cmd.add_argument("--readouts", type=Path, metavar="FILE",
                             help="apply sourced inputs before writing the model")
    symbols_cmd = commands.add_parser("symbols", help="verify and print a compiled model's author name map")
    symbols_cmd.add_argument("package", type=Path)
    check = commands.add_parser("check", help="verify queries, projections, invariants and expectations")
    check.add_argument("source", type=Path)
    check.add_argument("-o", "--output", type=Path, help="write JSON with model, query, result and frames")
    check.add_argument("--readouts", type=Path, metavar="FILE",
                       help="attach experimental readouts and apply any mapped quantitative inputs")
    check.add_argument("--entity-refs", type=Path, metavar="FILE", help="attach an external entity identity map")
    add_check_options(check)
    study = commands.add_parser("study", help="reproduce checks and assertions from a JSON task list")
    study.add_argument("manifest", type=Path)
    study.add_argument("-o", "--output", type=Path, help="save the study and its checked task reports")
    refs = commands.add_parser("compare-refs", help="compare external entity identities from two checked reports")
    refs.add_argument("left", type=Path)
    refs.add_argument("right", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "assist":
            sys.exit(run_assist(args))
        if args.command == "verify":
            message, code = verify_artifact(args)
            print(message)
            if code:
                sys.exit(code)
            return
        if args.command == "study":
            from author_study import run_study
            result = run_study(args.manifest, output=args.output)
            for task in result["tasks"]:
                print(f"{task['id']}: {task['status']}")
            print(f"study: {result['status']}")
            if result["status"] != "PASS":
                sys.exit(1 if result["status"] == "FAIL" else 3)
            return
        if args.command == "compare-refs":
            from author_entity_refs import compare_entity_refs
            from author_readouts import distinct_keys
            left, right = [json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=distinct_keys)
                           for path in (args.left, args.right)]
            print(json.dumps(compare_entity_refs(left, right), indent=2, ensure_ascii=False))
            return
        if args.command == "symbols":
            package = args.package.read_bytes()
            from open_world import FAMILY
            from molir import decode_cbor
            if decode_cbor(package)[:4] == ["Molish", 1, 0, FAMILY]:
                base, _, _ = parse(package, FAMILY)
                digest, symbols = read_symbols(base)
            else:
                digest, symbols = read_symbols(package)
            print(json.dumps({"modelDigest": dg(package).hex(), "symbolsDigest": digest.hex(),
                              "symbols": symbols}, indent=2))
            return
        if args.output and args.source.resolve() == args.output.resolve():
            raise ValueError("output would overwrite the source")
        if args.readouts and args.output and args.readouts.resolve() == args.output.resolve():
            raise ValueError("output would overwrite the readouts document")
        if getattr(args, "entity_refs", None) and args.output and args.entity_refs.resolve() == args.output.resolve():
            raise ValueError("output would overwrite the entity references")
        if args.command == "compile":
            model, package, engine = compile_file(args.source)
            for message in model.diagnostics:
                print(f"warning: {message}", file=sys.stderr)
            if args.readouts is not None:
                if model.open_relations:
                    raise ValueError("apply quantitative inputs before declaring uncertain relations")
                model, package, engine, _ = with_readouts(model, package, engine, args.readouts)
            protect_imports(model, args.source, args.output)
            args.output.write_bytes(package)
        else:
            options = {key: value for key, value in vars(args).items() if key not in ("command", "source", "output")}
            model, report = check_files(args.source, options)
            protect_imports(model, args.source, args.output)
            for message in model.diagnostics:
                print(f"warning: {message}", file=sys.stderr)
            if args.output:
                args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            elif "staticRelations" in report:
                print(json.dumps({"staticRelations": report["staticRelations"]}))
            if "obligations" in report and not args.output:
                print(json.dumps({"obligations": report["obligations"]}, ensure_ascii=False))
            if "openWorld" in report:
                from open_world import world_lines
                for line in world_lines(report):
                    print(line)
                sys.exit(check_exit_code(report))
            for line in property_lines(report):
                print(line)
            show_initials = "initialCases" in report and (args.all_initials or args.reachable_bindings or "scopedExpectations" in report)
            numbers = print_initial_contexts(report["initialCases"]) if show_initials else None
            for name, outcome in report["queries"].items():
                detail = outcome["stop"]
                if outcome["verdict"] == "YES":
                    detail = " → ".join(event["rule"] for event in outcome["events"]) or "initial state"
                    if "targetBinding" in outcome:
                        detail += ", " + binding_detail(outcome["targetBinding"])
                elif outcome["verdict"] == "NO":
                    detail = negative_detail(outcome)
                if "cases" in outcome:
                    proved = sum(case["verdict"] != "UNKNOWN" for case in outcome["cases"])
                    detail += f", {outcome['quantifier']}, {proved}/{len(report['initialCases'])} cases proved"
                print(f"{name}: {outcome['verdict']} ({detail})")
                if args.all_initials:
                    print_case_coverage(outcome, numbers)
                if args.observations:
                    print_observations(outcome)
                if name in args.binding_targets:
                    print_endpoint_bindings(outcome)
                if args.explain:
                    print_explanation(outcome)
                if "projection" in outcome:
                    goal = outcome["projection"]["goal"]
                    print(f"  contact view target: {' & '.join(goal['retained'])}")
                    if goal["omitted"]:
                        print(f"  checked only in full query: {' & '.join(goal['omitted'])}")
            for name, item in report.get("theorems", {}).items():
                pending = [model.compiled_rules[r["ruleId"]][0] for r in item["ruleChecks"] if r["status"] != "PASS"]
                detail = "unproved rules: " + ", ".join(pending) if pending else "all initial counts and bounds"
                print(f"theorem {name}: {item['status']} ({item.get('stop', detail)})")
            for name, row in report["invariants"].items():
                bad = report["invariants"][row.get("decisivePart", name)]["violation"]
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
                    detail = row.get("reason", bad["stop"])
                if "cases" in bad:
                    proved = sum(case["verdict"] != "UNKNOWN" for case in bad["cases"])
                    detail += f", {proved}/{len(report['initialCases'])} initial cases proved"
                if "parts" in row:
                    detail = (f"violation case {row['decisivePart']}, {detail}" if "decisivePart" in row else
                              f"all {len(row['parts'])} violation tests excluded")
                label = "lemma" if "using" in row else "invariant"
                print(f"{label} {name}: {row['status']} ({detail})")
                if args.all_initials:
                    print_case_coverage(bad, numbers, invariant=True)
                if args.observations:
                    print_observations(bad)
                if name in args.binding_targets:
                    print_endpoint_bindings(bad)
                if args.explain:
                    print_explanation(bad)
            for name, row in report["expectations"].items():
                print(f"expect {row['expected']} {name}: {row['status']}")
            for row in report.get("scopedExpectations", []):
                detail = ", ".join(f"#{numbers[c['caseId']] if numbers else 1} {c['verdict']}" for c in row["cases"])
                print(f"expect {row['expected']} {row['query']} when initial {row['whenInitial']}: "
                      f"{row['status']} ({row.get('reason', detail)})")
            for comparison in report.get("comparisons", []):
                print_comparison(comparison)
            if "readouts" in report:
                from author_readouts import format_readout
                for row in report["readouts"]:
                    print(format_readout(row))
            if "quantitativeInputs" in report:
                inputs = report["quantitativeInputs"]
                print(f"{len(inputs['mappings'])} quantitative input mappings, model {inputs['modelDigest']}")
            if "thresholds" in report:
                from author_threshold import threshold_lines
                for analysis in report["thresholds"]:
                    for line in threshold_lines(analysis):
                        print(line)
            if "cycleAlignments" in report:
                from author_cycle import cycle_lines
                for analysis in report["cycleAlignments"]:
                    for line in cycle_lines(analysis):
                        print(line)
            if "sourceWithdrawals" in report:
                from author_withdrawal import withdrawal_lines
                from author_readouts import withdrawal_readout_lines
                for analysis in report["sourceWithdrawals"]:
                    if analysis["scope"] == "verified-witnesses":
                        from author_withdrawal_trace import witness_withdrawal_lines
                        lines = witness_withdrawal_lines(analysis)
                    else:
                        lines = withdrawal_lines(analysis)
                    if analysis.get("affectedInputs"):
                        names = ", ".join(item["counter"] for item in analysis["affectedInputs"])
                        print(f"withdraw {analysis['source']} from {analysis['query']}: "
                              f"quantitative evidence requires reassessment for {names} "
                              f"(original model {analysis['formalVerdict']})")
                        print(f"  supporting evidence in scope {analysis['scope']}:")
                    for line in lines:
                        print(line)
                    for line in withdrawal_readout_lines(analysis.get("readouts", [])):
                        print(line)
            if "reachableBindings" in report:
                from author_reachable_bindings import print_reachable_bindings
                for listing in report["reachableBindings"]:
                    print_reachable_bindings(listing)
            if "minimalBlocks" in report:
                from author_minimal_blocks import format_minimal_blocks
                for analysis in report["minimalBlocks"]:
                    for line in format_minimal_blocks(analysis):
                        print(line)
            if "minimalSupports" in report:
                from author_minimal_supports import support_lines
                for analysis in report["minimalSupports"]:
                    for line in support_lines(analysis):
                        print(line)
            if "stories" in report:
                from author_story import story_lines
                for analysis in report["stories"]:
                    for line in story_lines(analysis):
                        print(line)
            if "observables" in report:
                from author_observable import observable_lines
                for analysis in report["observables"]:
                    for line in observable_lines(analysis):
                        print(line)
            if "mustReach" in report:
                from author_eventual import must_reach_lines
                for analysis in report["mustReach"]:
                    for line in must_reach_lines(analysis):
                        print(line)
            if "dependencies" in report:
                from author_dependencies import dependency_lines
                for name, item in report["dependencies"].items():
                    for line in dependency_lines(name, item, report["dependencyViews"][name]):
                        print(line)
            if "entityRefs" in report:
                print(f"entity references: {args.entity_refs}")
            code = check_exit_code(report, all_initials=args.all_initials, compare_when=args.compare_when)
            if code:
                sys.exit(code)
    except (OSError, ValueError) as error:
        if args.command == "assist":
            print(json.dumps({"error": str(error)}, ensure_ascii=False))
            sys.exit(2)
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
