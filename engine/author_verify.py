"""Offline verification against explicit trusted inputs, with no network access."""

import argparse
import json
import tempfile
from pathlib import Path

from author import AuthorModel
from author_readouts import distinct_keys
from author_temporal import verify_temporal
from capacity_bound import capacity_checks
from count_bound import count_bound_checks
from finite import Engine, cbor, closure_checks_per_state
from molir import (AF_QUERY, TEMPORAL_QUERY_PREFIX, decode_cbor, dg, parse,
                      replay_witness, verify_capacity_bound, verify_chain, verify_closure, verify_conservation, verify_count_bound,
                      verify_derivation, verify_extended_case, verify_key_conflict, verify_query, verify_unwritten)
from linear_proof import cost as derivation_cost
from molish_version import BUILD_ID, VERSION
from unwritten import writer_restrictions


REPORT_FORMAT = 2


def provenance():
    return {"reportFormat": REPORT_FORMAT, "toolVersion": VERSION, "buildId": BUILD_ID}


def check_files(source, options):
    """Hash and check exactly the bytes read, including optional quantitative inputs."""
    from molish import check_queries
    model = AuthorModel()
    raw = source.read_bytes()
    model.read(raw.decode("utf-8"), source)
    package, engine = model.package()
    inputs = {"source": dg(raw).hex()}
    if model.import_digests:
        inputs["imports"] = model.import_digests
    options = options.copy()
    with tempfile.TemporaryDirectory() as tmp:
        for field, label in (("readouts", "readouts"), ("entity_refs", "entityRefs")):
            if options.get(field) is None:
                continue
            data = Path(options[field]).read_bytes()
            inputs[label] = dg(data).hex()
            options[field] = Path(tmp) / (label + ".json")
            options[field].write_bytes(data)
        report = check_queries(model, package, engine, **options)
    report["provenance"] = {**provenance(), "sha256": inputs}
    return model, report


def add_verify_command(commands):
    verify = commands.add_parser("verify", help="verify a certificate or reproduce a complete JSON report offline")
    verify.add_argument("artifact", type=Path, help="JSON report or binary result certificate")
    group = verify.add_mutually_exclusive_group(required=True)
    group.add_argument("--source", type=Path, help="original .mol source for a check report")
    group.add_argument("--study", type=Path, help="original trusted study manifest")
    group.add_argument("--model", type=Path, help="original compiled model for a binary certificate")
    verify.add_argument("--query", type=Path, help="original binary query for --model")
    verify.add_argument("--readouts", type=Path, help="original quantitative input for --source")
    verify.add_argument("--entity-refs", type=Path, help="original external identities for --source")
    verify.add_argument("--check-options", nargs=argparse.REMAINDER, metavar="OPTION",
                        help="original check options for --source, e.g. --check-options --explain")


def match_report(original, computed):
    if not isinstance(original, dict):
        raise ValueError("expected a JSON report object")
    identity = original.get("provenance")
    if not isinstance(identity, dict) or identity.get("reportFormat") != REPORT_FORMAT:
        raise ValueError("missing or unsupported report provenance")
    elif identity != computed["provenance"]:
        raise ValueError("report tool version, build or input SHA-256 mismatch")
    # Distinguish JSON booleans from numbers and reject nonfinite values.
    def canonical(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if canonical(original) != canonical(computed):
        raise ValueError("report differs from the result reproduced from the supplied inputs and options")


VERDICTS = ("YES", "NO", "UNKNOWN")


def verify_certificate(package, query, result):
    """Verify an aggregate result or one AF case directly, without searching for a proof."""
    try:
        fields = decode_cbor(query)
        from open_world import WORLD_QUERY, verify_worlds
        if isinstance(fields, list) and fields[:4] == ["Molish", 1, 0, WORLD_QUERY]:
            return "open-world result", verify_worlds(package, query, result)
        from arithmetic_v2 import NUMERIC_QUERY, verify_numeric
        if isinstance(fields, list) and fields[:4] == ["Molish", 1, 0, NUMERIC_QUERY]:
            return "numeric property", verify_numeric(package, query, result)
        from response import PROPERTY_QUERY, verify_property
        if isinstance(fields, list) and fields[:4] == ["Molish", 1, 0, PROPERTY_QUERY]:
            return "path property", verify_property(package, query, result)
        from refinement import REFINEMENT_QUERY, verify_refinement
        if isinstance(fields, list) and fields[:4] == ["Molish", 1, 0, REFINEMENT_QUERY]:
            return "refinement", verify_refinement(package, query, result)
        from induction import INDUCTION_QUERY, verify_induction
        if isinstance(fields, list) and fields[:4] == ["Molish", 1, 0, INDUCTION_QUERY]:
            return "induction theorem", verify_induction(package, query, result)
        if isinstance(fields, list) and fields[:4] == ["Molish", 1, 0, AF_QUERY]:
            from author_eventual import verify_must_reach
            return "AF case", verify_must_reach(package, query, result)
        if query.startswith(TEMPORAL_QUERY_PREFIX):
            verify_temporal(package, query, result)
            return "temporal result", VERDICTS[decode_cbor(result)[4][2]]
        return "reachability result", _verify_state_result(package, query, result)
    except (IndexError, TypeError, KeyError, AttributeError, OverflowError, AssertionError) as exc:
        raise ValueError("malformed model, query or result certificate") from exc


def _verify_state_result(package, query, result):
    _, quantifier, target, forbidden, limits = verify_query(package, query)
    if quantifier not in (0, 1) or len(limits) != 4 or any(type(n) is not int or not 1 <= n < 2**32 for n in limits):
        raise ValueError("invalid state query quantifier or limits")
    engine = Engine(parse(package, 0)[0])
    if (not isinstance(target, list) or len(target) != 2 or
            any(sort not in engine.sort for sort in target[0]) or not isinstance(target[1], list)):
        raise ValueError("invalid state query target")
    writer_restrictions(engine, forbidden)
    model_id, query_id, verdict, covered, stop, cases = parse(result, 2)
    if (model_id, query_id) != (dg(package), dg(query)):
        raise ValueError("result binding mismatch")
    if not isinstance(cases, list) or len(cases) > limits[0] or sum(len(cbor(case)) for case in cases) > limits[3]:
        raise ValueError("result exceeds case budget")
    initials = {dg(cbor(state)) for state in engine.start}
    checked = set()
    outcomes = set()
    readers = {0: replay_witness, 1: verify_closure, 2: verify_unwritten, 3: verify_chain,
               4: verify_key_conflict, 5: verify_conservation, 7: verify_count_bound, 8: verify_capacity_bound,
               9: verify_derivation, 10: verify_extended_case, 11: verify_extended_case, 12: verify_extended_case}
    states = checks = 0
    share_checks = any(case[1] in (7, 8, 9, 10, 11, 12) for case in cases)
    for start, kind, proof in cases:
        case_id = dg(cbor(start))
        if case_id not in initials or case_id in checked or kind not in readers:
            raise ValueError("invalid initial case or unsupported proof kind")
        checked.add(case_id)
        if kind == 12:
            from population_symmetry import population_cost
            n_states, n_checks = population_cost(engine, target, proof)
            states += n_states
        elif kind in (10, 11):
            from phase_induction import _phase_cost
            n_checks = _phase_cost(engine, len(proof[2])) if kind == 10 else 1 + len(engine.rules)
            states += 1
        elif kind == 9:
            n_states, n_checks = derivation_cost(engine, proof)
            states += n_states
        else:
            states += len(proof[0]) + 1 if kind == 0 else len(proof) if kind == 1 else 1
        if states > limits[1]:
            raise ValueError("result exceeds state budget")
        if share_checks:
            if kind == 0:
                checks += len(proof[0]) + 1  # Replay the listed events and the final target.
            elif kind == 1:
                checks += len(proof) * closure_checks_per_state(engine, target)
            elif kind == 3:
                checks += len(proof)
            elif kind == 5:
                checks += 1 + len(engine.rules)
            elif kind == 7:
                checks += count_bound_checks(proof[1])
            elif kind == 8:
                checks += capacity_checks(engine, proof)
            elif kind in (9, 10, 11, 12):
                checks += n_checks
            else:
                checks += 1
            if checks > limits[2]:
                raise ValueError("proof exceeds shared check budget")
        readers[kind](package, query, result, case_id)
        outcomes.add(int(kind != 0))
    complete = checked == initials
    expected = quantifier if quantifier in outcomes else (1 - quantifier if complete else 2)
    if (covered != int(complete) or verdict != expected or stop not in range(6) or
            (stop == 0) != complete or (stop == 1) != (not complete and quantifier in outcomes) or
            (stop == 2 and len(cases) != limits[0])):
        raise ValueError("aggregate verdict or initial coverage disagrees with certificates")
    return VERDICTS[verdict]


def verify_artifact(args):
    from author_study import StudyOptions, run_study
    from molish import add_check_options, check_exit_code
    if args.model is not None:
        if args.query is None or args.readouts or args.entity_refs or args.check_options is not None:
            raise ValueError("a binary result requires exactly --model and --query")
        kind, verdict = verify_certificate(args.model.read_bytes(), args.query.read_bytes(), args.artifact.read_bytes())
        return f"verified {kind}: {verdict}", 3 if verdict == "UNKNOWN" else 0
    if args.query is not None:
        raise ValueError("--query requires --model")
    original = json.loads(args.artifact.read_bytes(), object_pairs_hook=distinct_keys)
    if args.study is not None:
        if args.readouts or args.entity_refs or args.check_options is not None:
            raise ValueError("study inputs and options come from the supplied manifest")
        report = run_study(args.study)
        match_report(original, report)
        status = report["status"]
        return f"reproduced study: {status}", {"PASS": 0, "FAIL": 1, "UNKNOWN": 3}[status]
    parser = StudyOptions(add_help=False, allow_abbrev=False)
    add_check_options(parser)
    options = vars(parser.parse_args(args.check_options or []))
    options.update(readouts=args.readouts, entity_refs=args.entity_refs)
    _, report = check_files(args.source, options)
    match_report(original, report)
    code = check_exit_code(report, all_initials=options["all_initials"], compare_when=options["compare_when"])
    if code == 0 and any(row["verdict"] == "UNKNOWN" for row in report["queries"].values()):
        code = 3
    return "reproduced check: " + {0: "PASS", 1: "FAIL", 3: "UNKNOWN"}[code], code
