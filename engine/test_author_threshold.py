"""A minimum is certified at the first YES and its immediate NO predecessor."""

import unittest

from author_threshold import minimum_threshold
from finite03 import cbor
from molish04 import dg, replay_witness, verify_closure
from test_author_properties import compile_text


MODEL = """
model Instrument
entities Device = Sample
counter A of Sample unit count max 20 readonly
counter B of Sample unit count max 20
state Mode of Sample = idle, acquired
initial A = 9
rule acquire when is(Mode, idle) -> set(Mode, acquired) & increase B by 4
"""
PAIR = """
query tight = is(Mode, acquired) & A <= B
query loose = A <= B + 1 & is(Mode, acquired)
"""


class ThresholdTests(unittest.TestCase):
    def test_adjacent_replayable_bounds_and_unchanged_package(self):
        compiled = compile_text(MODEL + PAIR)
        _, package, engine = compiled
        self.assertEqual(package, compile_text(MODEL)[1])
        result = minimum_threshold(*compiled, ("tight", "loose", 20, "1/7"), closure_only=True)
        self.assertTrue(result["complete"])
        self.assertEqual((result["minimumTick"], result["minimumValue"]), (5, "5/7"))
        case = dg(cbor(engine.start[0]))
        for key, tick, verifier in (("lowerNo", 4, verify_closure), ("upperYes", 5, replay_witness)):
            proof = result["boundaries"][key]
            self.assertEqual(proof["tick"], tick)
            checked = verifier(package, bytes.fromhex(proof["queryCbor"]), bytes.fromhex(proof["resultCbor"]), case)
            self.assertEqual(len(checked if key == "lowerNo" else checked[0]), 2)
        self.assertLess(len(result["probes"]), 10)

    def test_all_no_zero_and_guarded_history(self):
        compiled = compile_text(MODEL + PAIR)
        no = minimum_threshold(*compiled, ("tight", "loose", 4))
        self.assertEqual((no["status"], set(no["boundaries"])), ("none-in-range", {"lowerNo"}))
        self.assertIsNone(no["minimumTick"])
        temporal = compile_text(MODEL + """
query t = occurs acquire >= 1 & B + 5 >= A
query u = B + 8 >= A & occurs acquire >= 1
""")
        zero = minimum_threshold(*temporal, ("t", "u", 0))
        self.assertEqual((zero["minimumTick"], set(zero["boundaries"])), (0, {"upperYes"}))
        proof = zero["boundaries"]["upperYes"]
        checked = replay_witness(temporal[1], bytes.fromhex(proof["queryCbor"]), bytes.fromhex(proof["resultCbor"]),
                                 dg(cbor(temporal[2].start[0])))
        self.assertEqual(len(checked[1]), 1)

    def test_static_multiple_initial_cases_budgets_and_restrictions(self):
        text = MODEL.replace("initial A = 9", "initial case A = 2\ninitial case A = 7")
        for quantifier, tick in (("any", 2), ("each", 7)):
            compiled = compile_text(text + f"query {quantifier} t = A <= 0\nquery {quantifier} u = A <= 1")
            self.assertEqual(minimum_threshold(*compiled, ("t", "u", 12))["minimumTick"], tick)
        for options in ({"budget": 1}, {"max_initials": 1}, {"max_checks": 1, "closure_only": True}):
            result = minimum_threshold(*compiled, ("t", "u", 12), **options)
            self.assertEqual((result["status"], result["minimumValue"]), ("undetermined", None))
            self.assertFalse(result["complete"])
            self.assertLessEqual(result["checks"], result["budget"])
        blocked = compile_text(MODEL + PAIR + "query tz = tight without acquire\nquery uz = loose without acquire")
        self.assertEqual(minimum_threshold(*blocked, ("tz", "uz", 19))["status"], "none-in-range")
        with self.assertRaisesRegex(ValueError, "interventions"):
            minimum_threshold(*blocked, ("tight", "uz", 19))

    def test_decreasing_lower_cutoff_can_cross_zero_and_use_strict_inequalities(self):
        text = MODEL + """
query t = B > 11
query u = B > 9
"""
        result = minimum_threshold(*compile_text(text), ("t", "u", 40))
        self.assertEqual(result["minimumTick"], 4)

    def test_reject_nonmonotone_changed_context_and_invalid_units(self):
        compiled = compile_text(MODEL + PAIR + """
query equal = is(Mode, acquired) & A == B + 1
query context = is(Mode, idle) & A <= B + 1
query allq = is(Mode, acquired) & B <= 1
query each every = is(Mode, acquired) & A <= B + 1
query extra = is(Mode, acquired) & A <= B + 1 & B <= A
query fast = is(Mode, acquired) & A <= B + 2
""")
        for request in [("tight", q, 7) for q in ("tight", "equal", "context", "allq", "every", "extra")] + [
            ("loose", "tight", 7), ("tight", "fast", 2**31), ("tight", "loose", -1),
            ("tight", "loose", 1, "1/0"), ("tight", "loose", 1, "1e1000000"), ("tight", "loose", 1, 0)]:
            with self.subTest(request=request), self.assertRaises(ValueError):
                minimum_threshold(*compiled, request)
