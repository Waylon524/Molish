"""Initial expectations use biological initial states and individually verified cases."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


CASES = """model InitialChoices
entities Cell = C
state Mode of C readonly = first, second, third
state Output of C = off, on
initial case default
initial case is(Mode, second)
initial case is(Mode, third)
rule switch when is(Mode, first) -> set(Output, on)
query active = is(Output, on)
query switched = occurs switch >= 1
query each every = is(Output, on)
expect reachable active
"""


class InitialExpectations(unittest.TestCase):
    def test_selective_coverage_shares_query_and_proof(self):
        ordinary = check_queries(*compile_text(CASES))
        for name in ("active", "switched"):
            expectations = f"expect reachable {name} when initial is(Mode, first)\n"
            first = check_queries(*compile_text(CASES + expectations))
            self.assertEqual(first["modelCbor"], ordinary["modelCbor"])
            self.assertEqual(first["queries"][name]["resultCbor"], ordinary["queries"][name]["resultCbor"])
            self.assertEqual(first["scopedExpectations"][0]["status"], "PASS")
            second = check_queries(*compile_text(CASES + expectations
                                   + f"expect unreachable {name} when initial is(Mode, second)\n"))
            self.assertEqual(second["queries"][name]["queryCbor"], ordinary["queries"][name]["queryCbor"])
            self.assertEqual(len(second["queries"][name]["cases"]), 2)
            self.assertEqual([r["status"] for r in second["scopedExpectations"]], ["PASS", "PASS"])
            self.assertEqual(second["queries"]["every"], ordinary["queries"]["every"])

    def test_zero_matches_unknown_and_known_failure(self):
        source = (CASES + "expect unreachable active when initial is(Mode, third)\n"
                  + "expect reachable active when initial is(Output, off)\n"
                  + "expect unreachable switched when initial is(Output, on)\n")
        report = check_queries(*compile_text(source), max_initials=2)
        third, all_three, empty = report["scopedExpectations"]
        self.assertEqual(third["status"], "UNKNOWN")
        self.assertEqual(third["cases"][0]["stop"], "initial limit")
        self.assertEqual(all_three["status"], "FAIL")
        self.assertEqual([c["verdict"] for c in all_three["cases"]], ["YES", "NO", "UNKNOWN"])
        self.assertEqual((empty["status"], empty["reason"], empty["cases"]), ("FAIL", "no matching initial case", []))
        self.assertEqual(report["expectations"]["active"]["status"], "PASS")
        self.assertEqual(report["queries"]["active"]["stop"], "decisive")

    def test_counter_at_start_and_biological_fault(self):
        source = (EXAMPLES / "ventricular-calcium-clearance.mol").read_text()
        source = "\n".join(line for line in source.splitlines() if " when initial " not in line)
        source += ("\nquery ending = occurs release >= 1 & Free == 0 & ATP == 0\n"
                   "expect reachable ending when initial is(Drive, balanced) & ATP == 1\n"
                   "expect unreachable ending when initial is(Drive, balanced) & ATP == 0\n")
        normal = check_queries(*compile_text(source), all_initials=True)
        self.assertEqual([r["status"] for r in normal["scopedExpectations"]], ["PASS", "PASS"])
        faulty = source.replace("rule extrude when is(Drive, outward_Ca)", "rule extrude when is(Drive, balanced)")
        report = check_queries(*compile_text(faulty))
        self.assertEqual([r["status"] for r in report["scopedExpectations"]], ["PASS", "FAIL"])
        failed, = report["scopedExpectations"][1]["cases"]
        proof, = [c for c in report["queries"]["ending"]["cases"] if c["caseId"] == failed["caseId"]]
        self.assertEqual([e["rule"] for e in proof["events"]], ["release", "extrude", "extrude"])

    def test_relations_count_and_reachable_binding_analysis(self):
        source = """model Members
entities Protein = P1, P2
dynamic marked(Protein)
initial case default
initial case marked(P2)
query seen(p: Protein) = marked(p)
query missing = not marked(P2)
expect unreachable seen when initial count(x: Protein where marked(x)) == 0
expect reachable missing when initial not marked(P2)
"""
        report = check_queries(*compile_text(source), reachable_bindings=[["seen"]])
        self.assertEqual([r["status"] for r in report["scopedExpectations"]], ["PASS", "PASS"])
        self.assertTrue(report["reachableBindings"][0]["complete"])
        with self.assertRaisesRegex(ValueError, "current-state"):
            compile_text(CASES + "expect reachable active when initial occurs switch >= 1\n")
        with self.assertRaisesRegex(ValueError, "duplicate initial expectation"):
            compile_text(source + "expect unreachable missing when initial not marked(P2)\n")
        with self.assertRaisesRegex(ValueError, "unknown entity"):
            compile_text(source + "expect reachable seen when initial marked(p)\n")

    def test_cli_status_and_single_initial(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trial.mol"
            cli = [sys.executable, "-B", str(EXAMPLES.parents[1] / "engine" / "molish.py"), "check", str(path)]
            for source, extra, code, message in [
                (CASES + "expect unreachable active when initial is(Mode, third)", ["--max-initials", "1"], 3, "#3 UNKNOWN"),
                (CASES + "expect reachable active when initial is(Output, on)", [], 1, "no matching initial case"),
                (CASES.replace("initial case is(Mode, second)\ninitial case is(Mode, third)\n", "")
                 + "expect reachable every when initial is(Mode, first)", [], 0, "#1 YES"),
            ]:
                path.write_text(source)
                result = subprocess.run(cli + extra, capture_output=True, text=True)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn(message, result.stdout)
