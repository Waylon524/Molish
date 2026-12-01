"""Compute time-bounded first-hit probabilities from a Molish state query with PRISM."""

import argparse
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


EPSILON = "1e-8"


class Diagnostic(ValueError):
    def __init__(self, code, **details):
        super().__init__(code)
        self.data = {"code": code, **details}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise Diagnostic("DUPLICATE_KEY", key=key)
        obj[key] = value
    return obj


def nonnegative_double(value, parameter):
    try:
        if type(value) not in (int, Decimal, Fraction) or value < 0:
            raise ValueError()
        converted = float(value)
        if not math.isfinite(converted) or (value and not converted):
            raise ValueError()
    except (ArithmeticError, ValueError):
        raise Diagnostic("INVALID_NUMBER", parameter=parameter) from None
    return converted


def require_fields(obj, required, path=""):
    if not isinstance(obj, dict):
        raise Diagnostic("EXPECTED_OBJECT", parameter=path or "config")
    missing = required.difference(obj)
    extra = obj.keys() - required
    if missing:
        raise Diagnostic("MISSING_FIELD", parameter=path + min(missing))
    if extra:
        raise Diagnostic("UNKNOWN_FIELD", parameter=path + min(extra))


def configuration(raw):
    def invalid_constant(token):
        raise Diagnostic("INVALID_NUMBER", value=token)
    config = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object, parse_float=Decimal,
                        parse_constant=invalid_constant)
    require_fields(config, {"query", "timeSeconds", "rateUnit", "rateScope", "rates"})
    if not isinstance(config["query"], str) or not config["query"].strip():
        raise Diagnostic("INVALID_QUERY_NAME", parameter="query")
    nonnegative_double(config["timeSeconds"], "timeSeconds")
    for field, expected in (("rateUnit", "s^-1"), ("rateScope", "perEnabledBinding")):
        if config[field] != expected:
            raise Diagnostic("UNSUPPORTED_RATE_CONVENTION", parameter=field, expected=expected)
    if not isinstance(config["rates"], dict):
        raise Diagnostic("EXPECTED_OBJECT", parameter="rates")
    for rule, law in config["rates"].items():
        path = f"rates.{rule}."
        if isinstance(law, dict) and "value" not in law:
            raise Diagnostic("MISSING_RATE", rule=rule, parameter=path + "value")
        require_fields(law, {"value", "source"}, path)
        nonnegative_double(law["value"], path + "value")
        if not isinstance(law["source"], str) or not law["source"].strip():
            raise Diagnostic("MISSING_SOURCE", rule=rule, parameter=path + "source")
    return config


def prism_inputs(graph, horizon):
    successors = defaultdict(list)
    for edge in graph["transitions"]:
        rate = nonnegative_double(Fraction(edge["rate"]), "aggregate transition rate")
        successors[edge["from"]].append((rate, edge["to"]))
    count = graph["stateCount"]
    model = ["ctmc", "", "module molish", f"  s : [0..{max(count - 1, 1)}] init 0;"]
    for origin in range(count):
        row = successors[origin]
        if row and not math.isfinite(sum(rate for rate, _ in row)):
            raise Diagnostic("INVALID_NUMBER", parameter="total exit rate", state=origin)
        # Terminal states retain their occupancy for every finite observation horizon.
        branches = " + ".join(f"{rate} : (s'={dest})" for rate, dest in row or [(1.0, origin)])
        model.append(f"  [] s={origin} -> {branches};")
    target = " | ".join(f"s={s}" for s in graph["targetStates"]) or "false"
    model.extend(["endmodule", "", f'label "goal" = {target};'])
    prop = f'P=? [ F<={nonnegative_double(horizon, "timeSeconds")} "goal" ]\n'
    return ("\n".join(model) + "\n").encode("ascii"), prop.encode("ascii")


def run_prism(executable, model, prop, metadata):
    command = str(Path(executable).resolve()) if os.sep in executable else executable
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        (work / "model.prism").write_bytes(model)
        (work / "query.props").write_bytes(prop)
        try:
            run = subprocess.run([command, "model.prism", "query.props", "-explicit", "-epsilon", EPSILON],
                                 cwd=work, capture_output=True, text=True, timeout=60)
        except OSError as exc:
            raise Diagnostic("BACKEND_UNAVAILABLE", message=str(exc)) from exc
        except subprocess.TimeoutExpired as exc:
            raise Diagnostic("BACKEND_TIMEOUT", seconds=60) from exc
    log = run.stdout + "\n" + run.stderr
    version = re.search(r"^Version:\s*(\S+)", log, re.M)
    if version:
        metadata["version"] = version[1]
    # PRISM may report numerical errors in stdout with exit status zero.
    error = re.search(r"^(?:Error|Fatal error):[^\n]*", log, re.M | re.I)
    if run.returncode or error:
        raise Diagnostic("BACKEND_ERROR", message=error[0] if error else log.strip()[-1000:])
    results = re.findall(r"^Result:\s*([0-9.+eE-]+)(?:[ \t]+\([^\r\n()]*\))?[ \t]*$", log, re.M)
    if len(results) != 1 or not version:
        raise Diagnostic("UNEXPECTED_BACKEND_OUTPUT", message="Expected one probability and a PRISM version")
    try:
        answer = float(results[0])
    except ValueError:
        raise Diagnostic("INVALID_BACKEND_PROBABILITY", value=results[0]) from None
    if not 0 <= answer <= 1:
        raise Diagnostic("INVALID_BACKEND_PROBABILITY", value=results[0])
    return answer


def analyze(args, report):
    raw = args.config.read_bytes()
    report["configSha256"] = digest(raw)
    config = configuration(raw)
    # Keep the validated JSON for export without converting Decimal rates to strings or binary floats.
    report["config"] = raw.decode("utf-8").strip()
    engine = args.engine_dir.resolve()
    if not (engine / "molir.py").is_file():
        raise Diagnostic("MISSING_MOLISH_ENGINE", parameter="--engine-dir", path=str(engine))
    sys.path.insert(0, str(engine))
    from mapping import MappingError, build_mapping
    from molish_version import BUILD_ID

    report["molishBuildId"] = BUILD_ID
    try:
        graph = build_mapping(args.model, config)
    except MappingError as exc:
        raise Diagnostic(exc.code, message=str(exc), **exc.details) from exc
    graph = dict(graph)
    report["modelSha256"] = graph.pop("modelSha256")
    report["querySha256"] = graph.pop("querySha256")
    report["mapping"] = graph
    model, prop = prism_inputs(graph, config["timeSeconds"])
    report["prism"] = {"engine": "explicit", "epsilon": float(EPSILON),
                       "modelSha256": digest(model), "propertySha256": digest(prop)}
    if args.export_dir:
        args.export_dir.mkdir(parents=True, exist_ok=True)
        (args.export_dir / "model.prism").write_bytes(model)
        (args.export_dir / "query.props").write_bytes(prop)
    report["probability"] = run_prism(args.prism, model, prop, report["prism"])
    report["status"] = "OK"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--prism", default="prism", help="PRISM command or executable path")
    parser.add_argument("--engine-dir", type=Path, default=Path(__file__).resolve().parent.parent.parent / "engine")
    parser.add_argument("--output", type=Path, help="JSON report (defaults to stdout)")
    parser.add_argument("--export-dir", type=Path, help="also write model.prism and query.props")
    args = parser.parse_args()
    outputs = [args.output] if args.output else []
    if args.export_dir:
        outputs.extend(args.export_dir / name for name in ("model.prism", "query.props"))
    destinations = {p.resolve() for p in outputs}
    if len(destinations) != len(outputs) or destinations.intersection((args.model.resolve(), args.config.resolve())):
        parser.error("Output paths must be distinct from each other and from both inputs")
    report = {"status": "BLOCKED"}
    try:
        analyze(args, report)
    except Diagnostic as exc:
        report["diagnostic"] = exc.data
    except (ValueError, OSError, ImportError) as exc:
        report["diagnostic"] = {"code": "INVALID_INPUT", "message": str(exc)}
    config_json = report.pop("config", None)
    data = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if config_json is not None:
        data = data[:-2] + ',\n  "config": ' + config_json + "\n}"
    data += "\n"
    if args.output:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
                staged = Path(tmp) / "report.json"
                staged.write_text(data, encoding="utf-8")
                os.replace(staged, args.output)
        except OSError as exc:
            print(f"Cannot write report: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(data)
    return 0 if report["status"] == "OK" else 2


if __name__ == "__main__":
    raise SystemExit(main())
