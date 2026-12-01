"""Target identity and monotonic restriction checks for intervention comparisons."""

import unittest

from author_compare import compare_queries
from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


class ComparisonTests(unittest.TestCase):
    def test_instance_bans_and_binding_identity(self):
        compiled = compile_text("""model Activation
entities Protein = A, B
state Flag of Protein = idle, active
rule turn(p: Protein) when is(Flag, p, idle) -> set(Flag, p, active)
query base(x: Protein) = is(Flag, x, active)
query first(y: Protein) = is(Flag, y, active) without turn(A)
query second(y: Protein) = is(Flag, y, active) without turn(B)
query whole(x: Protein) = is(Flag, x, active) without turn
query both(x: Protein) = is(Flag, x, active) without turn(B), turn(A)
query each universal(x: Protein) = is(Flag, x, active) without turn
query idle(x: Protein) = is(Flag, x, idle) without turn
""")
        report = check_queries(*compiled)
        def compare(a, b):
            return compare_queries(compiled[0], report, a, b)
        changed = compare("base", "first")["cases"][0]
        self.assertEqual(changed["bindings"], [{"x": "A"}, {"y": "B"}])
        self.assertFalse(changed["sameBinding"])
        self.assertTrue(compare("base", "second")["cases"][0]["sameBinding"])
        self.assertEqual(compare("first", "both")["added"], ["turn(B)"])
        self.assertEqual(compare("first", "whole")["cases"][0]["outcome"], "blocked")
        for before, after in [("whole", "both"), ("both", "whole"), ("first", "first"), ("whole", "first"),
                              ("first", "second"), ("base", "universal"), ("base", "idle"), ("other", "base")]:
            with self.subTest(pair=(before, after)), self.assertRaises(ValueError):
                compare(before, after)

    def test_semantic_goal_order_and_specialized_instance(self):
        source = (EXAMPLES / "kinesin-32.mol").read_text()
        goal = "bound(HeadB, S3) & bound(HeadA, S2)"
        compiled = compile_text(source + f"""
query one_window = {goal} without land(HeadA, HeadB, S1, S2)
query wrong_window = {goal} without land(HeadA, HeadB, S1, S8)
query all_windows = {goal} without land
""")
        report = check_queries(*compiled)
        compare = lambda a, b: compare_queries(compiled[0], report, a, b)
        self.assertEqual(compare("two_steps", "one_window")["added"], ["land(HeadA, HeadB, S1, S2)"])
        self.assertEqual(compare("one_window", "all_windows")["added"], ["land"])
        for before, after in [("two_steps", "wrong_window"), ("all_windows", "one_window")]:
            with self.subTest(pair=(before, after)), self.assertRaises(ValueError):
                compare(before, after)

    def test_rule_and_state_bans_cannot_replace_each_other(self):
        source = (EXAMPLES / "channel-gating.mol").read_text()
        compiled = compile_text(source + """
query empty_binding = passed(I, C) without open_by_signal()
query both_bans = passed(I, C) without open_by_signal(), entering is(Gate, open)
""")
        report = check_queries(*compiled)
        compare = lambda a, b: compare_queries(compiled[0], report, a, b)
        # A zero-parameter rule has exactly one binding.
        for before, after in [("empty_binding", "via_voltage"), ("via_voltage", "empty_binding"),
                              ("via_voltage", "without_opening"), ("without_opening", "via_voltage")]:
            with self.subTest(pair=(before, after)), self.assertRaises(ValueError):
                compare(before, after)
        self.assertEqual(compare("via_voltage", "both_bans")["added"], ["entering is(Gate, open)"])


if __name__ == "__main__":
    unittest.main()
