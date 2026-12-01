"""Offline verification against explicit trusted inputs, with no network access."""

import argparse
import json
import tempfile
from pathlib import Path

from author import AuthorModel
from author_readouts import distinct_keys
from author_temporal import verify_temporal
from finite03 import Engine, cbor
from molish04 import (CASE_VERSION, TEMPORAL_QUERY_PREFIX, decode_cbor, dg, envelope_body, parse,
                      replay_witness, verify_chain, verify_closure, verify_conservation,
                      verify_key_conflict, verify_query, verify_unwritten)
from molish_version import BUILD_ID, VERSION
from unwritten import writer_restrictions


def provenance():
    return {"reportFormat": 1, "toolVersion": VERSION, "buildId": BUILD_ID}


def check_files(source, options):
    """Hash and check exactly the bytes read, including optional quantitative inputs."""
    from molish import check_queries
    model = AuthorModel()
    raw = source.read_bytes()
    model.read(raw.decode("utf-8"), source)
    package, engine = model.package()
    inputs = {"source": dg(raw).hex()}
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
    verify.add_argument("--legacy", action="store_true", help="explicitly allow a JSON report without provenance")
    verify.add_argument("--check-options", nargs=argparse.REMAINDER, metavar="OPTION",
                        help="original check options for --source, e.g. --check-options --explain")


def match_report(original, computed, legacy):
    if not isinstance(original, dict):
        raise ValueError("expected a JSON report object")
    identity = original.get("provenance")
    if "provenance" not in original and legacy:
        del computed["provenance"]
    elif not isinstance(identity, dict) or identity.get("reportFormat") != 1:
        raise ValueError("missing or unsupported report provenance (unversioned reports require --legacy)")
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
        if isinstance(fields, list) and fields and fields[0] == "Molish.AF":
            from author_eventual import verify_must_reach
            return "AF case", verify_must_reach(package, query, result)
        if query.startswith(TEMPORAL_QUERY_PREFIX):
            verify_temporal(package, query, result)
            return "temporal result", VERDICTS[decode_cbor(result)[4][2]]
        return "reachability result", _verify_state_result(package, query, result)
    except (IndexError, TypeError, KeyError, AttributeError, OverflowError, AssertionError) as exc:
        raise ValueError("malformed model, query or result certificate") from exc


def _verify_state_result(package, query, result):
    core_digest, quantifier, target, forbidden, limits = verify_query(package, query)
    if quantifier not in (0, 1) or len(limits) != 4 or any(type(n) is not int or not 1 <= n < 2**32 for n in limits):
        raise ValueError("invalid state query quantifier or limits")
    engine = Engine(parse(parse(package, 0)[0], 0, 3))
    if (not isinstance(target, list) or len(target) != 2 or
            any(sort not in engine.sort for sort in target[0]) or not isinstance(target[1], list)):
        raise ValueError("invalid state query target")
    writer_restrictions(engine, forbidden)
    envelope = decode_cbor(result)
    version = envelope[2]
    if version not in CASE_VERSION.values():
        raise ValueError("unsupported state result version")
    model_id, query_id, inner = envelope_body(envelope, 2, version)
    core_id, nested_query_id, verdict, covered, stop, cases = parse(inner, 2, 3 if version == 4 else version)
    if (model_id, query_id, core_id, nested_query_id) != (dg(package), dg(query), core_digest, dg(parse(query, 1)[1])):
        raise ValueError("result binding mismatch")
    if not isinstance(cases, list) or len(cases) > limits[0] or sum(len(cbor(case)) for case in cases) > limits[3]:
        raise ValueError("result exceeds case budget")
    initials = {dg(cbor(state)) for state in engine.start}
    checked = set()
    outcomes = set()
    readers = (replay_witness, verify_closure, verify_unwritten, verify_chain, verify_key_conflict, verify_conservation)
    states = 0
    for start, kind, proof in cases:
        case_id = dg(cbor(start))
        if case_id not in initials or case_id in checked or kind not in CASE_VERSION or CASE_VERSION[kind] > version:
            raise ValueError("invalid initial case or unsupported proof kind")
        checked.add(case_id)
        states += len(proof[0]) + 1 if kind == 0 else len(proof) if kind == 1 else 1
        if states > limits[1]:
            raise ValueError("result exceeds state budget")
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
        if args.query is None or args.readouts or args.entity_refs or args.check_options is not None or args.legacy:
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
        match_report(original, report, args.legacy)
        status = report["status"]
        return f"reproduced study: {status}", {"PASS": 0, "FAIL": 1, "UNKNOWN": 3}[status]
    parser = StudyOptions(add_help=False, allow_abbrev=False)
    add_check_options(parser)
    options = vars(parser.parse_args(args.check_options or []))
    options.update(readouts=args.readouts, entity_refs=args.entity_refs)
    _, report = check_files(args.source, options)
    match_report(original, report, args.legacy)
    code = check_exit_code(report, all_initials=options["all_initials"], compare_when=options["compare_when"])
    if code == 0 and any(row["verdict"] == "UNKNOWN" for row in report["queries"].values()):
        code = 3
    return "reproduced check: " + {0: "PASS", 1: "FAIL", 3: "UNKNOWN"}[code], code
