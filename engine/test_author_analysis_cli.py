"""The shipped compiler and optional analyses must all use the same measured initial state."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class QuantitativeAnalysisCLI(unittest.TestCase):
    def test_evidence_changes_threshold_and_the_compiled_model(self):
        cli = Path(__file__).with_name("molish.py")
        source = """model MeasuredPool
entities Material = Pool
counter Amount of Pool unit molecules max 20 readonly
source Assay = human "example" "measured pool" "1" "urn:example:pool"
query empty = Amount <= 0
query one = Amount <= 1
query seven = Amount == 7
"""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            mol, evidence = folder / "pool.mol", folder / "readouts.json"
            package, output = folder / "pool.cbor", folder / "report.json"
            mol.write_text(source, encoding="utf-8")
            row = {"id": "pool", "source": "Assay", "figure": "example", "query": "seven",
                   "whenInitial": "all", "reference": {"external": "assay blank"},
                   "readout": "pool count", "window": "initial", "outcome": "measured",
                   "unit": "molecules", "frame": "single_pool", "values": {"sample": 7}}
            mapping = {"counter": "Amount", "whenInitial": "all", "take": "pool.sample",
                       "unit": "molecules", "frame": "single_pool", "targetUnit": "molecules", "scale": "1"}
            evidence.write_text(json.dumps({"version": 2, "model": "MeasuredPool", "readouts": [row],
                                            "inputs": [mapping]}), encoding="utf-8")

            def run(command, *args):
                return subprocess.run([sys.executable, "-B", str(cli), command, str(mol), *map(str, args)],
                                      text=True, capture_output=True)

            bare = run("compile", "-o", package)
            self.assertEqual(bare.returncode, 0, bare.stderr)
            baseline = package.read_bytes()
            compiled = run("compile", "--readouts", evidence, "-o", package)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            self.assertNotEqual(baseline, package.read_bytes())
            checked = run("check", "--readouts", evidence, "--threshold", "empty", "one", "20",
                          "--withdraw-source", "Assay", "seven", "-o", output)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(package.read_bytes().hex(), result["modelCbor"])
            self.assertEqual(result["queries"]["seven"]["verdict"], "YES")
            threshold, = result["thresholds"]
            self.assertEqual(threshold["modelDigest"], result["modelDigest"])
            self.assertEqual(threshold["minimumTick"], 7)
            self.assertEqual(threshold["boundaries"]["lowerNo"]["tick"], 6)
            withdrawal, = result["sourceWithdrawals"]
            self.assertEqual(withdrawal["inputEvidenceStatus"], "requires-reassessment")
            self.assertEqual([item["counter"] for item in withdrawal["affectedInputs"]], ["Amount"])
