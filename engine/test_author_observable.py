"""Projected counts follow the observed witness and preserve uncertainty."""
from pathlib import Path
import unittest

from author import AuthorModel, compile_file
from author_observable import observable_counts
from molish import check_queries

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "author"


class ObservableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiled = compile_file(EXAMPLES / "subunit-readout.mol")
        cls.report = check_queries(*cls.compiled)

    def count(self, variables, budget=50):
        return observable_counts(*self.compiled, self.report, ["two_marked", "tagged", *variables], budget=budget)

    def test_counting_two_members_in_one_complex(self):
        source = self.report["queries"]["two_marked"]
        self.assertEqual(len(source["events"]), 2)
        for columns, expected in [(["c"], [0, 1, 1]), (["s"], [0, 1, 2]), (["s", "c"], [0, 1, 2])]:
            row = self.count(columns)
            self.assertTrue(row["complete"])
            self.assertEqual([s["count"] for s in row["cases"][0]["steps"]], expected)

    def test_budget_is_shared_across_all_steps(self):
        row = self.count(["s"], budget=1)
        self.assertEqual(row["checks"], 1)
        self.assertFalse(row["complete"])
        self.assertTrue(any(s["count"] is None and "atLeast" in s for s in row["cases"][0]["steps"]))
        for bad in (["s", "s"], ["x"], []):
            with self.assertRaises(ValueError):
                self.count(bad)

    def test_temporal_patterns_replay_against_the_trace_history(self):
        model = AuthorModel()
        source = (EXAMPLES / "subunit-readout.mol").read_text()
        model.read(source + "\nquery ever(s: Subunit) = occurs mark(s) >= 1\n"
                   "query no_marks = two_marked without mark\n", "history")
        package, engine = model.package()
        report = check_queries(model, package, engine)
        def measure(*args):
            return observable_counts(model, package, engine, report, args, budget=50)
        self.assertEqual([s["count"] for s in measure("two_marked", "ever", "s")["cases"][0]["steps"]], [0, 1, 2])
        absent = measure("no_marks", "ever", "s")["cases"][0]
        self.assertEqual((absent["status"], absent["steps"]), ("no-witness", []))

    def test_missing_case_and_invariant(self):
        model = AuthorModel()
        source = (EXAMPLES / "subunit-readout.mol").read_text()
        model.read(source + "\ninitial case default\ninitial case is(Label, Beta1, marked)\n"
                   "invariant never_marked = not (is(Label, Beta1, marked))\n", "invariant")
        package, engine = model.package()
        report = check_queries(model, package, engine, all_initials=True, max_initials=1)
        result = observable_counts(model, package, engine, report, ["never_marked", "tagged", "s"], budget=100)
        self.assertFalse(result["complete"])
        self.assertEqual({case["status"] for case in result["cases"]}, {"complete", "unknown"})
