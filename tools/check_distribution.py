"""Exercise the public v2 CLI from an extracted distribution and an empty working directory."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "author"


def run(directory, *args, expected=0):
    command = [sys.executable, "-I", str(ROOT / "bin" / "molish"), *map(str, args)]
    proc = subprocess.run(command, cwd=directory, text=True, capture_output=True)
    if proc.returncode != expected:
        raise RuntimeError(f"{args}: expected exit {expected}, got {proc.returncode}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout


def main():
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        if "2.0.0" not in run(directory, "--version").split():
            raise ValueError("expected tool version 2.0.0")
        model = directory / "model.cbor"
        run(directory, "compile", EXAMPLES / "kinesin-32.mol", "-o", model)
        run(directory, "symbols", model)
        manifest = EXAMPLES / "mechanism-checks.study.json"
        report = directory / "report.json"
        run(directory, "study", manifest, "-o", report)
        run(directory, "verify", report, "--study", manifest)
        result = json.loads(report.read_bytes())
        print(f"Verified {len(result['tasks'])} study tasks and "
              f"{sum(len(task['assertions']) for task in result['tasks'])} assertions")

        # Reproduce complete reports, then verify the embedded certificates on their own.
        query = directory / "query.cbor"
        certificate = directory / "certificate.cbor"
        for example, group, name, expected in (
                ("modular-cycle", "refinements", "transfer", "YES"),
                ("open-recognition", "queries", "sensitive", "CONTINGENT"),
                ("modular-dimers", "queries", "odd", "NO")):
            source = EXAMPLES / (example + ".mol")
            run(directory, "check", source, "-o", report)
            run(directory, "verify", report, "--source", source)
            result = json.loads(report.read_bytes())
            row = result[group][name]
            if row["verdict"] != expected:
                raise ValueError(f"{example}: expected {name} to be {expected}")
            model.write_bytes(bytes.fromhex(result["modelCbor"]))
            query.write_bytes(bytes.fromhex(row["queryCbor"]))
            certificate.write_bytes(bytes.fromhex(row["resultCbor"]))
            run(directory, "verify", certificate, "--model", model, "--query", query)
        print("Verified cross-scale safety, open relations and modular arithmetic offline")

        # Test a consumer of a bare query. The deployment gate declares which verdict it needs.
        manifest = directory / "gate.study.json"
        model = EXAMPLES / "competitive-inhibition.mol"
        expected = {"path": ["queries", "recovery", "verdict"], "equals": "YES"}
        task = {"id": "competition", "model": {"path": str(model)}, "expect": [expected]}
        study = {"version": 1, "tasks": [task], "budgets": {"maxChecks": 1}}
        for status, code, budget, verdict in (("UNKNOWN", 3, 1, "YES"), ("FAIL", 1, 100000, "NO"),
                                              ("PASS", 0, 100000, "YES")):
            study["budgets"]["maxChecks"] = budget
            expected["equals"] = verdict
            manifest.write_text(json.dumps(study), encoding="utf-8")
            run(directory, "study", manifest, "-o", report, expected=code)
            result = json.loads(report.read_bytes())
            if result["status"] != status:
                raise ValueError(f"expected archived status {status}")
            run(directory, "verify", report, "--study", manifest, expected=code)
        result["tasks"][0]["report"]["queries"]["recovery"]["verdict"] = "NO"
        report.write_text(json.dumps(result), encoding="utf-8")
        run(directory, "verify", report, "--study", manifest, expected=2)
        print("Verified PASS=0, FAIL=1, invalid=2 and UNKNOWN=3")


if __name__ == "__main__":
    main()
