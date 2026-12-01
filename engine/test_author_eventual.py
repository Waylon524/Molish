"""All maximal finite-system runs, including goal-free cycles and deadlocks."""

import unittest

from author_eventual import must_reach, verify_must_reach, verify_must_reach_report
from finite import cbor
from molir import AF_CASE, parse, pack
from test_author_properties import EXAMPLES, compile_text


CHANNEL = (EXAMPLES / "channel-gating.mol").read_text() + """
query starts_closed = is(Gate, closed)
"""
BRANCH = """
model Branch
entities Sample = S
state Phase of S = start, bypass, done
rule finish when is(Phase, start) -> set(Phase, done)
rule detour when is(Phase, start) -> set(Phase, bypass)
rule finish_detour when is(Phase, bypass) -> set(Phase, done)
query done = is(Phase, done)
"""


class EventualTests(unittest.TestCase):
    def test_channel_all_three_proof_forms_and_same_model(self):
        compiled = compile_text(CHANNEL)
        self.assertEqual(compiled[1], compile_text((EXAMPLES / "channel-gating.mol").read_text())[1])
        for name, verdict, kind in (("transported", "NO", "cycle"), ("guaranteed_without_close", "YES", "rank"),
                                     ("without_opening", "NO", "deadlock"), ("starts_closed", "YES", "rank")):
            with self.subTest(name=name):
                row = must_reach(*compiled, name)
                case, = row["cases"]
                self.assertEqual((row["verdict"], case["kind"]), (verdict, kind))
                self.assertTrue(row["complete"])
                self.assertEqual(verify_must_reach(compiled[1], bytes.fromhex(row["queryCbor"]),
                                                  bytes.fromhex(case["resultCbor"]), case["caseId"]), verdict)
        loop, = must_reach(*compiled, "transported")["cases"]
        self.assertEqual([e["rule"] for e in loop["events"]], ["open_by_signal", "close"])
        self.assertEqual(loop["loopStart"], 0)
        self.assertEqual(must_reach(*compiled, "starts_closed")["cases"][0]["rankedStates"], 0)
        with self.assertRaisesRegex(ValueError, "state goal"):
            must_reach(*compiled, "signal_after_transit")

    def test_branching_prefix_and_paid_budget(self):
        compiled = compile_text(BRANCH)
        result = must_reach(*compiled, "done")
        self.assertEqual(result["cases"][0]["rankedStates"], 2)
        self.assertEqual(result["verdict"], "YES")
        for limits in (dict(budget=2), dict(max_checks=2)):
            with self.subTest(limits=limits):
                partial = must_reach(*compiled, "done", **limits)
                self.assertEqual(partial["verdict"], "UNKNOWN")
                self.assertEqual(partial["checks"], 2)
                self.assertNotIn("resultCbor", partial["cases"][0])
        with_loop = compile_text(BRANCH + """
rule stall when is(Phase, bypass) -> set(Phase, bypass)
""")
        loop, = must_reach(*with_loop, "done")["cases"]
        self.assertEqual((loop["verdict"], loop["loopStart"]), ("NO", 1))
        self.assertEqual([e["rule"] for e in loop["events"]], ["detour", "stall"])

    def test_all_initials_and_absorbing_success(self):
        source = """
model Alternatives
entities Protein = P
state Form of P = virgin, mature, trapped
initial case is(Form, virgin)
initial case is(Form, trapped)
rule convert when is(Form, virgin) -> set(Form, mature)
rule lose when is(Form, mature) -> set(Form, trapped)
query possible = is(Form, mature)
"""
        compiled = compile_text(source)
        row = must_reach(*compiled, "possible")
        self.assertEqual(row["verdict"], "NO")
        self.assertEqual([case["verdict"] for case in row["cases"]], ["YES", "NO"])
        limited = must_reach(*compiled, "possible", max_initials=1)
        self.assertEqual(limited["verdict"], "UNKNOWN")
        self.assertFalse(limited["complete"])
        self.assertEqual(limited["cases"][1]["stop"], "initial limit")
        with self.assertRaisesRegex(ValueError, "coverage"):
            verify_must_reach_report(compiled[1], {**row, "cases": row["cases"][:1], "verdict": "YES"})
        with self.assertRaisesRegex(ValueError, "aggregate"):
            verify_must_reach_report(compiled[1], {**row, "verdict": "YES"})

    def test_certificate_tampering_and_model_binding(self):
        compiled = compile_text(CHANNEL)
        rank = must_reach(*compiled, "guaranteed_without_close")
        q = bytes.fromhex(rank["queryCbor"])
        case, = rank["cases"]
        original = bytes.fromhex(case["resultCbor"])
        wire = parse(original, AF_CASE)
        for payload in (wire[-1][1:], list(reversed(wire[-1])), wire[-1] * 2):
            with self.assertRaises(ValueError):
                verify_must_reach(compiled[1], q, pack(AF_CASE, wire[:-1] + [payload]))
        with self.assertRaises(ValueError):
            verify_must_reach(compiled[1], q, original, bytes(32))
        with self.assertRaises(ValueError):
            verify_must_reach(compile_text(BRANCH)[1], q, original)
        loop = must_reach(*compiled, "transported")
        q2 = bytes.fromhex(loop["queryCbor"])
        wire = parse(bytes.fromhex(loop["cases"][0]["resultCbor"]), AF_CASE)
        with self.assertRaises(ValueError):
            verify_must_reach(compiled[1], q, pack(AF_CASE, wire))
        with self.assertRaisesRegex(ValueError, "does not close"):
            verify_must_reach(compiled[1], q2, pack(AF_CASE, wire[:-1] + [[wire[-1][0], 1]]))
        with self.assertRaisesRegex(ValueError, "not a deadlock"):
            verify_must_reach(compiled[1], q2, pack(AF_CASE, wire[:-2] + ["deadlock", []]))

    def test_report_display_is_bound_to_property_proof_and_names(self):
        compiled = compile_text(CHANNEL)
        loop = must_reach(*compiled, "transported")
        for key, value in (("quantifier", "any"), ("fairness", "weak"), ("target", "guaranteed_without_close")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "property description"):
                verify_must_reach_report(compiled[1], {**loop, key: value})
        case, = loop["cases"]
        names = case["events"]
        for key, value in (("kind", "deadlock"), ("loopStart", 1), ("loopStart", False),
                           ("rankedStates", 2), ("certificateBytes", 1),
                           ("events", [{**names[0], "rule": "open_by_voltage"}, *names[1:]]),
                           ("events", [{**names[0], "binding": ["I"]}, *names[1:]])):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "displayed proof"):
                verify_must_reach_report(compiled[1], {**loop, "cases": [{**case, key: value}]})
        rank = must_reach(*compiled, "guaranteed_without_close")
        case, = rank["cases"]
        with self.assertRaisesRegex(ValueError, "displayed proof"):
            verify_must_reach_report(compiled[1], {**rank, "cases": [{**case, "rankedStates": 999}]})
