"""Exhaustive initial-case reporting keeps a shared budget and original certificates."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from author_temporal import verify_temporal
from finite03 import cbor
from molish import check_queries
from molish04 import decode_cbor, dg, replay_witness
from test_author_properties import EXAMPLES, compile_text


class AllInitialsTests(unittest.TestCase):
    def setUp(self):
        self.source = (EXAMPLES / "iron-response-elements.mol").read_text()
        self.source += ("\ninitial case is(Iron, high) & is(Occupancy, TfR1_3primeIREs, IRP_bound)\n"
                        "query initiation_history = occurs start_ferritin >= 1\n")

    def test_reports_verified_cases_for_both_quantifiers_and_invariants(self):
        compiled = compile_text(self.source)
        normal = check_queries(*compiled)
        report = check_queries(*compiled, all_initials=True)
        self.assertEqual(report["modelCbor"], normal["modelCbor"])
        ids = [row["caseId"] for row in report["initialCases"]]
        self.assertEqual(len(ids), 3)
        for name, expected in [("ferritin_starts", ["NO", "YES", "YES"]),
                               ("starts_in_each", ["NO", "YES", "YES"]),
                               ("tfr_decays", ["NO", "YES", "NO"])]:
            with self.subTest(name=name):
                standard, row = normal["queries"][name], report["queries"][name]
                self.assertEqual(row["queryCbor"], standard["queryCbor"])
                self.assertEqual(row["verdict"], standard["verdict"])
                self.assertTrue(row["allInitialsProved"])
                self.assertEqual([case["caseId"] for case in row["cases"]], ids)
                self.assertEqual([case["verdict"] for case in row["cases"]], expected)
                # The CBOR size on a row is for the complete case in the shared
                # result, including its original biological initial state.
                result = bytes.fromhex(row["resultCbor"])
                cases = decode_cbor(decode_cbor(result)[4][2])[4][5]
                sizes = {dg(cbor(case[0])).hex(): len(cbor(case)) for case in cases}
                for case in row["cases"]:
                    self.assertEqual(case["usage"]["caseBytes"], sizes[case["caseId"]])
                    if case["verdict"] == "YES":
                        states, _, _, _ = replay_witness(compiled[1], bytes.fromhex(row["queryCbor"]),
                                                        result, bytes.fromhex(case["caseId"]))
                        self.assertEqual(dg(cbor(states[0])).hex(), case["caseId"])
        for invariant in report["invariants"].values():
            self.assertEqual([case["verdict"] for case in invariant["violation"]["cases"]], ["NO"] * 3)

    def test_limits_leave_missing_cases_unknown_and_keep_a_decisive_temporal_result(self):
        compiled = compile_text(self.source)
        report = check_queries(*compiled, max_initials=2, all_initials=True)
        row = report["queries"]["initiation_history"]
        self.assertEqual((row["verdict"], row["stop"], row["coverageStop"]), ("YES", "decisive", "initial limit"))
        self.assertEqual([case["verdict"] for case in row["cases"]], ["NO", "YES", "UNKNOWN"])
        unknown = row["cases"][2]
        self.assertEqual(unknown["stop"], "initial limit")
        self.assertEqual(unknown["usage"], {"checks": 0, "states": 0, "caseBytes": 0})
        _, checked = verify_temporal(compiled[1], bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"]))
        self.assertCountEqual([case.hex() for case in checked], [case["caseId"] for case in row["cases"][:2]])
        limited = check_queries(*compiled, max_checks=4, all_initials=True)["queries"]["ferritin_starts"]
        self.assertEqual(limited["coverageStop"], "check limit")
        self.assertEqual(sum(case["usage"]["checks"] for case in limited["cases"]), 4)
        self.assertEqual(limited["cases"][1]["usage"]["checks"], 1)
        self.assertEqual(limited["cases"][2]["usage"]["checks"], 0)

    def test_cli_labels_partial_coverage_and_handles_one_initial(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trial.mol"
            path.write_text(self.source)
            cli = [sys.executable, "-B", str(EXAMPLES.parents[1] / "engine" / "molish.py"), "check", str(path),
                   "--all-initials", "--max-initials", "2"]
            result = subprocess.run(cli, capture_output=True, text=True)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("initial #3  UNKNOWN, initial limit", result.stdout)
            self.assertIn("2/3 cases proved", result.stdout)
            self.assertIn("Occupancy(TfR1_3primeIREs)=IRP_bound", result.stdout)
            path.write_text("model One\nentities Cell = C\nstate Phase of C = a, b\nquery q = is(Phase, a)\n")
            result = subprocess.run(cli, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("initial #1  YES", result.stdout)
