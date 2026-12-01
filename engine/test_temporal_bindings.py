"""Across events, named selector variables denote the same typed query binding."""

import unittest

from author_temporal import verify_temporal, verify_temporal_case
from molish import check_queries
from molir import TEMPORAL_QUERY, TEMPORAL_RESULT, pack, parse
from test_author_properties import EXAMPLES, compile_text


class TemporalVariableTests(unittest.TestCase):
    def test_sumo_events_cannot_borrow_a_different_modifiers_handoff(self):
        source = (EXAMPLES / "sumo-handoff.mol").read_text().split("\nquery ", 1)[0] + """
query paired(s: Modifier, e: CarrierSite) = is_e2(e) & sequence handoff(s, e) then conjugate(s, e)
query blocked(m: Modifier, c: CarrierSite) = is_e2(c) & sequence handoff(m, c) then conjugate(m, c) without conjugate(SumoA, Ubc9A), conjugate(SumoA, Ubc9B)
query global = sequence handoff then conjugate without conjugate(SumoA, Ubc9A), conjugate(SumoA, Ubc9B)
"""
        compiled = compile_text(source)
        report = check_queries(*compiled, comparisons=[("paired", "blocked")], explain=True, closure_only=True)
        result = report["queries"]["paired"]
        self.assertEqual(result["targetBinding"], {"s": "SumoA", "e": "Ubc9A"})
        self.assertEqual(result["goalConditions"][-1]["matchingSteps"], [1, 2])
        self.assertEqual(report["queries"]["global"]["verdict"], "YES")
        self.assertEqual(report["comparisons"][0]["verdicts"], ["YES", "NO"])
        self.assertTrue(report["queries"]["blocked"]["closureConditions"]["complete"])
        query, proof = (bytes.fromhex(result[k]) for k in ("queryCbor", "resultCbor"))
        raw = parse(proof, TEMPORAL_RESULT)
        raw[5][0][2][1][0] = compiled[0].entities["SumoB"][0]
        with self.assertRaisesRegex(ValueError, "GOAL"):
            verify_temporal(compiled[1], query, pack(TEMPORAL_RESULT, raw))
        with self.assertRaisesRegex(ValueError, "temporal condition|ENVELOPE"):
            verify_temporal(compiled[1], pack(1, parse(query, TEMPORAL_QUERY)), proof)
        with self.assertRaisesRegex(ValueError, "belong to Modifier"):
            compile_text(source + "query wrong(p: CarrierSite) = occurs handoff(p, Ubc9A) >= 1")

    def test_late_binding_sparse_prefixes_and_zero_initial_counts(self):
        source = """model Routing
entities Cargo = A, B, C
state Phase of A = first, second, done
static first_cargo(Cargo)
static last_cargo(Cargo)
fact first_cargo(A) & last_cargo(B)
rule start(p: Cargo) when is(Phase, first) & first_cargo(p) -> set(Phase, second)
rule end(q: Cargo, p: Cargo) when is(Phase, second) & last_cargo(q) & first_cargo(p) -> set(Phase, done)
query routed(x: Cargo, y: Cargo) = sequence start(x) then end(y, x)
query zero(x: Cargo) = occurs start(x) == 0
query duplicate(x: Cargo) = sequence start(x) then end(x, x)
query late(y: Cargo) = sequence start then end(y, A)
"""
        model, package, engine = compile_text(source)
        report = check_queries(model, package, engine, closure_only=True, binding_targets=["zero", "routed"])
        row = report["queries"]["routed"]
        self.assertEqual(row["bindingsAtEnd"]["matches"], [{"x": "A", "y": "B"}])
        self.assertEqual(report["queries"]["late"]["targetBinding"], {"y": "B"})
        self.assertEqual(report["queries"]["duplicate"]["verdict"], "NO")
        self.assertEqual(report["queries"]["zero"]["bindingsAtEnd"]["matches"], [{"x": p} for p in "ABC"])
        q, r = (bytes.fromhex(row[k]) for k in ("queryCbor", "resultCbor"))
        _, kind, checked = verify_temporal_case(package, q, r, bytes.fromhex(report["caseId"]))
        states = checked[0]
        self.assertEqual(kind, 0)
        self.assertEqual(states[0][3], ())
        self.assertEqual(states[1][3], ((0, 1, (model.entities["A"][0],)),))
        failed = report["queries"]["duplicate"]
        q = bytes.fromhex(failed["queryCbor"])
        forged = parse(bytes.fromhex(failed["resultCbor"]), TEMPORAL_RESULT)
        for state in forged[5][0][2]:
            state[3] = []
        with self.assertRaisesRegex(ValueError, "CLOSURE_EDGE"):
            verify_temporal(package, q, pack(TEMPORAL_RESULT, forged))

    def test_specialized_track_binds_even_when_event_operand_is_a_rule_constant(self):
        source = (EXAMPLES / "kinesin.mol").read_text().split("\nquery ", 1)[0] + """
query step(s: Station) = sequence lift(HeadA, HeadB, S0, s, S2) then land(HeadA, HeadB, s, S2)
query impossible(s: Station) = occurs lift(HeadA, HeadB, s, s, S2) >= 1
"""
        report = check_queries(*compile_text(source), explain=True, closure_only=True)
        self.assertEqual(report["queries"]["step"]["targetBinding"], {"s": "S1"})
        self.assertEqual(report["queries"]["step"]["goalConditions"][-1]["matchingSteps"], [1, 2])
        self.assertEqual(report["queries"]["impossible"]["verdict"], "NO")
