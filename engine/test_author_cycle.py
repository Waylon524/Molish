"""Cyclic order on checked event paths and static, typed structure assignments."""

import unittest

from author_cycle import _align
from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


class CycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prior = (EXAMPLES / "rotary-literature" / "prior.mol").read_text()
        cls.rotor = compile_text(cls.prior)
        cls.modifications = (EXAMPLES / "reversible-modification-cycle.mol").read_text()

    def compare(self, compiled, left, right, **options):
        report = check_queries(*compiled, align_cycles=[(left, right)], **options)
        return report, report["cycleAlignments"][0]

    def test_c8_whole_cycle_has_one_phase_and_respects_anchor(self):
        def compare(**opts):
            return self.compare(self.rotor, "near_eight", "load_eight",
                                cycle_bindings=["a", "b", "c"], **opts)[1]

        self.assertEqual(self.rotor[1], compile_text(self.prior.split("# Read one complete")[0])[1])
        match = {"leftStart": 1, "rightStart": 2, "length": 3, "offset": 1}
        self.assertEqual(compare()["cases"][0]["matches"], [match])
        self.assertEqual(compare(cycle_anchor=[1, 1])["status"], "NO")
        self.assertEqual(compare(cycle_anchor=[3, 1])["cases"][0]["matches"],
                         [dict(match, leftStart=3, rightStart=1)])
        two_turns = compare(cycle_length=6)
        self.assertEqual(two_turns["cases"][0]["matches"], [dict(match, length=6)])
        self.assertEqual(two_turns["checks"], compare()["checks"])
        with self.assertRaisesRegex(ValueError, "outside"):
            compare(cycle_anchor=[4, 1])
        with self.assertRaisesRegex(ValueError, "unknown cycle binding"):
            self.compare(self.rotor, "near_eight", "load_eight", cycle_bindings=["d"])
        with self.assertRaisesRegex(ValueError, "declared type"):
            self.compare(self.rotor, "eight_diagnostic_interval", "eight_diagnostic_interval",
                         cycle_bindings=["i", "x"])

    def test_partial_c9_requires_adjacent_positions_and_shared_budget(self):
        def compare(length, **opts):
            return self.compare(self.rotor, "even_nine", "branch_nine", cycle_length=length,
                                cycle_bindings=["a", "b", "c"], **opts)[1]

        self.assertEqual([m["offset"] for m in compare(1)["cases"][0]["matches"]], [0, 1, 2])
        negative = compare(2)
        self.assertEqual((negative["status"], negative["complete"]), ("NO", True))
        unknown = compare(2, analysis_budget=1)
        self.assertEqual((unknown["status"], unknown["complete"], unknown["checks"]), ("UNKNOWN", False, 1))
        partial = compare(1, analysis_budget=1)
        self.assertEqual((partial["status"], partial["complete"]), ("YES", False))

    def test_words_do_not_reflect_and_wraparound_supports_unequal_lengths(self):
        self.assertEqual(_align("ABC", "ACB", None, None, 100)["status"], "NO")
        self.assertEqual(_align("ABC", "CAB", 2, [3, 1], 100)["status"], "YES")
        self.assertEqual(_align("AB", "ABAB", None, None, 100)["status"], "NO")
        aligned = _align("AB", "BABA", 901, [2, 1], 10)
        self.assertEqual((aligned["checks"], aligned["matches"]),
                         (4, [{"leftStart": 2, "rightStart": 1, "length": 901}]))

    def test_event_reference_preserves_entities_and_requires_chemical_closure(self):
        compiled = compile_text(self.modifications + "\nquery open_path = occurs phosphorylate(A) >= 1\n")
        report, result = self.compare(compiled, "a_first", "b_first")
        left, right = [report["queries"][name] for name in result["queries"]]
        match, = result["cases"][0]["matches"]
        self.assertEqual(match, {"leftStart": 1, "rightStart": 3, "length": 4, "offset": 2})
        for i in range(match["length"]):
            e = left["events"][(match["leftStart"] - 1 + i) % 4]
            f = right["events"][(match["rightStart"] - 1 + i) % 4]
            self.assertEqual((e["rule"], e["binding"]), (f["rule"], f["binding"]))
        self.assertEqual(result["cases"][0]["caseId"], report["caseId"])
        _, opened = self.compare(compiled, "a_first", "open_path")
        self.assertEqual(opened["cases"][0]["reasons"], [None, "open-trace"])
        self.assertEqual((opened["status"], opened["complete"]), ("UNKNOWN", False))

    def test_positive_queries_from_distinct_initials_never_form_a_pair(self):
        compiled = compile_text("""
model Contexts
entities Object = O
entities Label = L
state Mode of O readonly = first, second
static known(Label)
fact known(L)
initial case is(Mode, first)
initial case is(Mode, second)
query a(x: Label) = known(x) & is(Mode, first)
query b(x: Label) = known(x) & is(Mode, second)
""")
        report, comparison = self.compare(compiled, "a", "b", cycle_bindings=["x"])
        self.assertTrue(all(q["verdict"] == "YES" for q in report["queries"].values()))
        self.assertEqual(comparison["status"], "UNKNOWN")
        self.assertCountEqual([r["sourceVerdicts"] for r in comparison["cases"]],
                              [["YES", "NO"], ["NO", "YES"]])
        _, limited = self.compare(compiled, "a", "b", cycle_bindings=["x"], max_initials=1)
        self.assertFalse(limited["complete"])
        self.assertIn("unresolved-query", [err for c in limited["cases"] for err in c["reasons"]])
