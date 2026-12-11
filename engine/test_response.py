"""Universal event properties, progress certificates and adversarial replays."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from molir import dg, pack, parse
from response import PROPERTY_QUERY, PROPERTY_RESULT, check_property, property_report, verify_property
from test_author_properties import EXAMPLES, compile_text


CYCLE = """model Cycle
entities Channel = C
state Gate of C = closed, open
rule signal when is(Gate, closed) -> set(Gate, open)
rule reset when is(Gate, open) -> set(Gate, closed)
rule stall when is(Gate, open) -> set(Gate, open)
property progress = occurs signal leads_to occurs reset
property reverse = occurs reset precedes occurs signal
property recurring = infinitely_often occurs signal without stall
property idle = is(Gate, closed) until occurs reset
property opens = is(Gate, closed) until is(Gate, open)
property later = occurs signal leads_to occurs signal without stall
property disappears = occurs signal leads_to occurs signal without reset, stall
"""
CLIENTS = (EXAMPLES / "event-response.mol").read_text()


def run(compiled, name, **limits):
    model, package, engine = compiled
    return check_property(package, engine, model.properties[name], **limits)


def wire(item):
    return bytes.fromhex(item["queryCbor"]), bytes.fromhex(item["resultCbor"])


class ResponseTests(unittest.TestCase):
    def test_shared_bindings_and_vacuity(self):
        compiled = compile_text(CLIENTS)
        for name in ("released", "engaged_first", "available", "no_engagement"):
            row = run(compiled, name)
            self.assertEqual(row["verdict"], "YES")
            self.assertEqual(row["fairness"], "none")
            with patch("response._search", side_effect=AssertionError):
                self.assertEqual(property_report(compiled[1], *wire(row)), row)
        self.assertEqual(run(compiled, "released")["cases"][0]["triggeredBindings"], 2)
        self.assertTrue(run(compiled, "no_engagement")["vacuous"])
        item = run(compiled, "blocked")
        self.assertEqual(item["verdict"], "NO")
        case, = item["cases"]
        self.assertEqual((case["binding"], case["kind"]), ({"p": "P1"}, "deadlock"))
        self.assertEqual(run(compiled, "repeated")["cases"][0]["kind"], "deadlock")

    def test_liveness_ignores_no_infinite_stall_and_requires_a_later_response(self):
        compiled = compile_text(CYCLE)
        for name in ("recurring", "opens", "later"):
            self.assertEqual(run(compiled, name)["verdict"], "YES")
        for name, kind in (("progress", "cycle"), ("reverse", "prefix"), ("idle", "prefix"),
                           ("disappears", "deadlock")):
            with self.subTest(name=name):
                report = run(compiled, name)
                self.assertEqual(report["cases"][0]["kind"], kind)
                self.assertEqual(verify_property(compiled[1], *wire(report)), "NO")
        loop, = run(compiled, "progress")["cases"]
        self.assertEqual([e["rule"] for e in loop["events"]], ["signal", "stall"])
        self.assertEqual(loop["loopStart"], 1)

    def test_initials_limits_and_no_premature_vacuity(self):
        source = CYCLE.replace("rule signal", """initial case is(Gate, closed)
initial case is(Gate, open)
rule signal""")
        compiled = compile_text(source + """
property first = occurs signal precedes occurs reset
property strong = is(Gate, closed) until is(Gate, open) without signal
""")
        self.assertEqual([c["verdict"] for c in run(compiled, "first")["cases"]], ["YES", "NO"])
        self.assertEqual([c["verdict"] for c in run(compiled, "strong")["cases"]], ["NO", "YES"])
        for kw in (dict(max_initials=1), dict(max_states=1), dict(max_checks=1), dict(max_bytes=1)):
            item = run(compiled, "recurring", **kw)
            self.assertEqual(item["verdict"], "UNKNOWN")
            self.assertFalse(item["complete"])
        self.assertNotIn("vacuous", run(compiled, "progress", max_checks=1))

    def test_checker_rejects_lies_about_coverage_decrease_and_progress(self):
        compiled = compile_text(CYCLE)
        q, result = wire(run(compiled, "recurring"))
        body = parse(result, PROPERTY_RESULT)
        for rows in ([], [["YES", []]], [["YES", [[0, 0]]]], [["YES", [[0]]]], [["YES", [[1, 0, 1]]]]):
            with self.assertRaises(ValueError):
                verify_property(compiled[1], q, pack(PROPERTY_RESULT, body[:2] + [rows]))
        other_q, other = wire(run(compiled, "progress"))
        with self.assertRaises(ValueError):
            verify_property(compiled[1], q, other)
        body = parse(other, PROPERTY_RESULT)
        for trace in (["cycle", [[1, []], [2, []]], 0], ["cycle", [[1, []], [3, []]], 0],
                      ["prefix", [[1, []]], 0], ["deadlock", [[1, []]], 0], ["cycle", [], 0]):
            fake = deepcopy(body)
            fake[2][0][1][1] = trace
            with self.assertRaises(ValueError):
                verify_property(compiled[1], other_q, pack(PROPERTY_RESULT, fake))

    def test_reject_foreign_bindings_and_malformed_selectors(self):
        compiled = compile_text(CLIENTS)
        q, result = wire(run(compiled, "blocked"))
        body = parse(result, PROPERTY_RESULT)
        fake = deepcopy(body)
        fake[2][0][1][0] = [compiled[0].entities["P2"][0]]
        with self.assertRaises(ValueError):
            verify_property(compiled[1], q, pack(PROPERTY_RESULT, fake))
        query = parse(q, PROPERTY_QUERY)
        query[1][4][1][1][0][2] = [[1, 100]]
        q2 = pack(PROPERTY_QUERY, query)
        with self.assertRaises(ValueError):
            verify_property(compiled[1], q2, pack(PROPERTY_RESULT, [dg(q2), *body[1:]]))
        with self.assertRaisesRegex(ValueError, "property parameters"):
            compile_text(CLIENTS + "\nproperty wrong(p: Client) = engage(p) leads_to release_trim(P1)\n")


if __name__ == "__main__":
    unittest.main()
