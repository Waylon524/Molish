"""Projected reachable identities retain the source target, interventions and initial cases."""

import unittest

from author import compile_file
from molish import check_queries
from molish04 import replay_witness
from test_author_properties import EXAMPLES, compile_text


def listing(compiled, request, **options):
    return check_queries(*compiled, reachable_bindings=[request], **options)["reachableBindings"][0]


class ReachableBindingsTests(unittest.TestCase):
    def test_cis_and_unrestricted_recover_different_pairs_across_paths(self):
        path = EXAMPLES / "igf2-h19-imprinting.mol"
        source = path.read_text()
        for text, expected in [(source, {"Igf2_P"}),
                               (source.replace("when in_cis(p, c) & igf2(p)", "when igf2(p)"), {"Igf2_M", "Igf2_P"})]:
            compiled = compile_text(text)
            ordinary = check_queries(*compiled, binding_targets=["both_genes"])
            report = check_queries(*compiled, binding_targets=["both_genes"], reachable_bindings=[["both_genes"]])
            self.assertEqual(report["modelCbor"], ordinary["modelCbor"])
            self.assertEqual(report["queries"], ordinary["queries"])
            self.assertEqual(len(report["queries"]["both_genes"]["bindingsAtEnd"]["matches"]), 1)
            coverage = report["reachableBindings"][0]
            self.assertTrue(coverage["complete"])
            self.assertEqual(coverage["totalBindings"], 16)
            reached = set()
            for row in coverage["rows"]:
                case, = row["cases"]
                if case["verdict"] == "YES":
                    self.assertEqual(row["binding"]["h"], "H19_M")
                    reached.add(row["binding"]["i"])
                    _, events, _, _ = replay_witness(compiled[1], bytes.fromhex(row["queryCbor"]),
                                                      bytes.fromhex(row["resultCbor"]), bytes.fromhex(case["caseId"]))
                    self.assertEqual(len(events), 2)
            self.assertEqual(reached, expected)

    def test_projection_keeps_existential_roles_and_interventions(self):
        compiled = compile_file(EXAMPLES / "meiotic-crossover.mol")
        all_pairs = listing(compiled, ["tetratype", "p", "m"])
        self.assertEqual(all_pairs["variables"], ["p", "m"])
        yes = [row for row in all_pairs["rows"] if row["cases"][0]["verdict"] == "YES"]
        self.assertEqual([(r["binding"]["p"], r["binding"]["m"]) for r in yes],
                         [(p, m) for p in ("P1", "P2") for m in ("M1", "M2")])
        for row in yes:
            case, = row["cases"]
            self.assertEqual(set(case["witnessBinding"]), {"p", "m", "u", "v"})
            self.assertNotEqual(case["witnessBinding"]["m"], case["witnessBinding"]["u"])
        blocked = listing(compiled, ["no_exchange", "p"])
        self.assertTrue(all(row["cases"][0]["verdict"] == "NO" for row in blocked["rows"]))

    def test_two_initials_temporal_identity_and_limits(self):
        compiled = compile_file(EXAMPLES / "aspartate-aminotransferase.mol")
        result = listing(compiled, ["product"])
        truth = {row["binding"]["n"]: {c["caseId"] for c in row["cases"] if c["verdict"] == "YES"}
                 for row in result["rows"]}
        self.assertEqual(len(truth["N15"]), 1)
        self.assertEqual(len(truth["N14"]), 1)
        self.assertEqual(truth["N14"] | truth["N15"], set(result["initialCases"]))
        history = listing(compiled, ["through_b6"])
        self.assertEqual([[c["verdict"] for c in row["cases"]] for row in history["rows"]],
                         [["NO", "YES"], ["NO", "NO"]])
        limited = listing(compiled, ["product"], max_initials=1)
        self.assertEqual(limited["unknownCases"], 2)
        self.assertTrue(all(row["cases"][1]["stop"] == "initial limit" for row in limited["rows"]))
        limited = listing(compiled, ["product"], analysis_budget=2)
        self.assertFalse(limited["complete"])
        self.assertLessEqual(limited["checks"], 2)
        self.assertEqual(limited["untestedBindings"], 1)
        self.assertEqual(limited["unknownCases"], 4)

    def test_invalid_projection_and_invariant_violations(self):
        compiled = compile_file(EXAMPLES / "meiotic-crossover.mol")
        for request in ([], ["missing"], ["tetratype", "p", "p"], ["tetratype", "alien"]):
            with self.assertRaises(ValueError):
                listing(compiled, request)
        invariant = listing(compiled, ["maternal_exchanged", "m"])
        self.assertEqual(invariant["targetKind"], "invariantViolation")
        self.assertTrue(invariant["complete"])
        self.assertTrue(all(row["cases"][0]["verdict"] == "NO" for row in invariant["rows"]))

    def test_outer_variable_in_member_count_and_event(self):
        source = (EXAMPLES / "nucleosome-assembly.mol").read_text() + """
query counted(d: Dimer, t: Template) = count(x: Dimer where loaded(x, t)) >= 2 & occurs deposit(d, t) >= 1
query divided = counted without deposit(D1, DNA_B), deposit(D2, DNA_A)
"""
        compiled = compile_text(source)
        for selected in ("d", "t"):
            coverage = listing(compiled, ["counted", selected])
            self.assertTrue(coverage["complete"])
            for row in coverage["rows"]:
                case, = row["cases"]
                self.assertEqual(case["verdict"], "YES")
                self.assertEqual(len(case["events"]), 2)
                self.assertEqual(set(case["witnessBinding"]), {"t", "d"})
        blocked = listing(compiled, ["divided", "t"])
        self.assertTrue(blocked["complete"])
        self.assertTrue(all(r["cases"][0]["verdict"] == "NO" for r in blocked["rows"]))
