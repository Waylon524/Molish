"""Production verification binds source bytes, reproduces whole reports and checks raw proofs."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from author import compile_file
from author_verify import verify_certificate
from molish import check_queries
from molish04 import pack, parse


HERE = Path(__file__).resolve().parent
GATE = HERE.parent / "examples" / "author" / "channel-gating.mol"


class ReleaseVerification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.model = self.root / "gate.mol"
        self.model.write_bytes(GATE.read_bytes())
        self.report = self.root / "report.json"

    def cli(self, *args, code):
        run = subprocess.run([sys.executable, str(HERE / "molish.py"), *map(str, args)],
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        return run.stdout + run.stderr

    def test_report_requires_exact_source_options_and_evidence(self):
        self.cli("check", self.model, "-o", self.report, "--must-reach", "transported", code=0)
        verify = ["verify", self.report, "--source", self.model, "--check-options", "--must-reach", "transported"]
        self.cli(*verify, code=0)
        self.cli(*verify[:4], code=2)
        doc = json.loads(self.report.read_bytes())
        doc["mustReach"][0]["cases"][0]["resultCbor"] += "00"
        self.report.write_text(json.dumps(doc))
        self.cli(*verify, code=2)
        self.model.write_bytes(self.model.read_bytes() + b"# equivalent model, different source\n")
        self.assertIn("SHA-256", self.cli(*verify, code=2))

    def test_unknown_exit_and_wrong_claim(self):
        self.model.write_text("model Gate\nentities Channel = C\nstate Gate of C = closed, open\n"
                              "rule open when is(Gate, closed) -> set(Gate, open)\nquery opened = is(Gate, open)\n")
        self.cli("check", self.model, "-o", self.report, "--max-checks", "1", code=0)
        self.assertIn("UNKNOWN", self.cli("verify", self.report, "--source", self.model,
                                         "--check-options", "--max-checks", "1", code=3))
        self.model.write_bytes(self.model.read_bytes() + b"expect unreachable opened\n")
        self.cli("check", self.model, "-o", self.report, code=1)
        self.assertIn("FAIL", self.cli("verify", self.report, "--source", self.model, code=1))

    def test_study_compares_provenance_byte_locks_and_all_claims(self):
        study = self.root / "study.json"
        study.write_text(json.dumps({"version": 1, "tasks": [{"id": "gate", "model": {"path": "gate.mol"},
            "expect": [{"path": ["queries", "transported", "verdict"], "equals": "YES"}]}]}))
        self.cli("study", study, "-o", self.report, code=0)
        verify = ["verify", self.report, "--study", study]
        self.cli(*verify, code=0)
        doc = json.loads(self.report.read_bytes())
        doc["tasks"][0]["assertions"][0]["actual"] = "NO"
        self.report.write_text(json.dumps(doc))
        self.cli(*verify, code=2)
        del doc["provenance"]
        self.report.write_text(json.dumps(doc))
        self.assertIn("provenance", self.cli(*verify, code=2))
        self.cli(*verify, "--legacy", code=2)
        self.report.write_text('{"tasks":[],"tasks":[]}')
        self.assertIn("duplicate", self.cli(*verify, code=2))

    def test_raw_proofs_replay_without_solve_and_reject_forged_aggregate(self):
        model, package, engine = compile_file(self.model)
        report = check_queries(model, package, engine, eventual=["transported"])
        with patch("molish.bounded", side_effect=AssertionError("should never search")):
            for outcome in report["queries"].values():
                query, result = (bytes.fromhex(outcome[key]) for key in ("queryCbor", "resultCbor"))
                self.assertEqual(verify_certificate(package, query, result)[1], outcome["verdict"])
            af, = report["mustReach"]
            self.assertEqual(verify_certificate(package, bytes.fromhex(af["queryCbor"]),
                             bytes.fromhex(af["cases"][0]["resultCbor"])), ("AF case", "NO"))
        known = report["queries"]["transported"]
        query, result = (bytes.fromhex(known[key]) for key in ("queryCbor", "resultCbor"))
        outer = parse(result, 2)
        inner = parse(outer[2], 2, 3)
        inner[2] = 1
        forged = pack(2, [*outer[:2], pack(2, inner, 3)])
        with self.assertRaisesRegex(ValueError, "aggregate"):
            verify_certificate(package, query, forged)
        unproved = check_queries(model, package, engine, max_checks=1)["queries"]["transported"]
        query, result = (bytes.fromhex(unproved[key]) for key in ("queryCbor", "resultCbor"))
        self.assertEqual(verify_certificate(package, query, result)[1], "UNKNOWN")
        outer = parse(result, 2)
        with self.assertRaisesRegex(ValueError, "binding"):
            verify_certificate(package, query, pack(2, [bytes(32), *outer[1:]]))
