"""Regression coverage for reproducible studies using the ordinary CLI and certificates."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from author import compile_file
from author_study import run_study
from molish import check_queries


EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "author"


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.manifest = folder / "study.json"
        self.model = folder / "gate.mol"
        self.model.write_bytes((EXAMPLES / "channel-gating.mol").read_bytes())
        self.task = {"id": "gate", "model": {"path": "gate.mol",
                     "sha256": hashlib.sha256(self.model.read_bytes()).hexdigest()},
                     "check": ["--must-reach", "transported"],
                     "expect": [{"path": ["mustReach", 0, "verdict"], "equals": "NO"}]}

    def save(self):
        self.manifest.write_text(json.dumps({"version": 1, "tasks": [self.task]}), encoding="utf-8")

    def test_cli_reproduces_normal_certificates_and_partial_status(self):
        self.save()
        cli = Path(__file__).with_name("molish.py")
        output = self.manifest.with_name("report.json")
        def run():
            return subprocess.run([sys.executable, "-B", str(cli), "study", str(self.manifest), "-o", str(output)],
                                  text=True, capture_output=True)
        process = run()
        self.assertEqual(process.returncode, 0, process.stderr)
        task, = json.loads(output.read_text())["tasks"]
        direct = check_queries(*compile_file(self.model), eventual=["transported"])
        self.assertEqual(task["report"], direct)
        doc = json.loads(self.manifest.read_text())
        doc["budgets"] = {"analysisBudget": 1}
        self.manifest.write_text(json.dumps(doc))
        self.assertEqual(run().returncode, 3)
        task, = json.loads(output.read_text())["tasks"]
        self.assertEqual(task["budgets"]["analysisBudget"], 1)
        self.assertEqual(task["assertions"][0]["status"], "UNKNOWN")
        self.assertEqual(task["report"]["mustReach"][0]["verdict"], "UNKNOWN")

    def test_hashes_paths_and_failures(self):
        self.task["expect"][0]["equals"] = "YES"
        self.save()
        self.assertEqual(run_study(self.manifest)["status"], "FAIL")
        with self.assertRaisesRegex(ValueError, "overwrite"):
            run_study(self.manifest, output=self.model)
        original = self.manifest.read_bytes()
        self.model.write_text(self.model.read_text() + "# changed source\n")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            run_study(self.manifest, output=self.manifest)
        self.assertEqual(original, self.manifest.read_bytes())

    def test_study_options_cannot_write_files_or_start_another_subcommand(self):
        self.task["check"] = ["--output", str(self.model)]
        self.save()
        with self.assertRaisesRegex(ValueError, "unrecognized arguments"):
            run_study(self.manifest)
