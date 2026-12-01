"""History-sensitive reachability and independent checks on the public wire bundles."""

import unittest
from copy import deepcopy

from author_temporal import solve_temporal, verify_temporal, verify_temporal_case
from finite import cbor
from molir import TEMPORAL_QUERY, TEMPORAL_RESULT, dg, pack, parse, replay_witness, verify_closure, verify_query
from test_author_properties import compile_text


LOOP = """model Pulse
entities Protein = A, B
static unit(Protein)
fact unit(A) & unit(B)
state Flag of A = low, high
rule pulse(p: Protein) when unit(p) -> set(Flag, high)
rule reset when is(Flag, high) -> set(Flag, low)
"""

LIMITS = [4, 1024, 100000, 65536]


class TemporalCertificateTests(unittest.TestCase):
    def setUp(self):
        self.model, self.package, base = compile_text(LOOP)
        self.case_id = dg(cbor(base.start[0]))
        self.pulse = self.model.forbidden(["pulse"])
        self.pulse_a = self.model.forbidden(["pulse(A)"])
        self.pulse_b = self.model.forbidden(["pulse(B)"])
        self.reset = self.model.forbidden(["reset"])

    def solve(self, guards, forbid=(), limits=LIMITS):
        return solve_temporal(self.package, 0, [[], guards], list(forbid), limits)

    def test_repeated_noop_and_product_progress(self):
        count = [10, self.pulse, 5, 2]
        ordered = [11, [self.pulse_a, self.pulse_a]]
        engine, q, r, decision = self.solve([count, ordered])
        self.assertEqual(decision[:3], [0, 1, 0])
        _, kind, (states, events, _, _) = verify_temporal_case(self.package, q, r, self.case_id)
        self.assertEqual(kind, 0)
        self.assertEqual([engine.history(s) for s in states], [(0, 0), (1, 1), (2, 2)])
        self.assertEqual(events[1][2], [])
        bio = replay_witness(self.package, q, r, self.case_id)[0]
        self.assertEqual(bio[1], bio[2])
        self.assertEqual(verify_query(self.package, q)[2], [[], [count, ordered]])
        self.assertEqual(verify_query(self.package, q)[0], dg(self.package))

    def test_comparison_saturation_and_sharing(self):
        for op, expected in enumerate((True, False, False, True, False, True)):
            guard = [10, [], op, 0]
            _, q, r, outcome = self.solve([guard])
            self.assertEqual(outcome[0] == 0, expected)
            verify_temporal(self.package, q, r)
        count = [10, self.pulse, 0, 1]
        more = [10, self.pulse, 4, 1]
        engine, q, r, outcome = self.solve([count, more])
        self.assertEqual(engine.caps, [2])
        self.assertEqual(outcome[0], 1)
        closed = verify_closure(self.package, q, r, self.case_id)
        self.assertEqual({engine.history(s) for s in closed}, {(0,), (1,), (2,)})

    def test_ground_event_and_ordinary_guard(self):
        seq = [11, [self.pulse_b, self.pulse_a]]
        guard = [0, 1, 0]
        engine, q, r, outcome = self.solve([seq, guard])
        self.assertEqual(outcome[0], 0)
        _, _, (states, events, _, _) = verify_temporal_case(self.package, q, r, self.case_id)
        self.assertEqual([row[1] for row in events], [[2], [1], []])
        # An unrelated reset between B and A leaves a partial subsequence intact.
        state, _ = engine.step(states[1], self.reset[0][1], ())
        self.assertEqual(engine.history(state), (1,))
        restricted = self.solve([seq, guard], self.pulse_b)
        self.assertEqual(restricted[-1][0], 1)
        verify_temporal(self.package, *restricted[1:3])

    def test_forged_history_witness_closure_and_foreign_model(self):
        guard = [10, self.pulse_a, 5, 2]
        _, q, r, _ = self.solve([guard])
        raw = parse(r, TEMPORAL_RESULT)
        raw[5][0][2][0].pop()
        with self.assertRaisesRegex(ValueError, "GOAL"):
            verify_temporal(self.package, q, pack(TEMPORAL_RESULT, raw))
        _, other_q, _, _ = self.solve([[10, self.pulse_a, 5, 1]])
        with self.assertRaisesRegex(ValueError, "BINDING"):
            verify_temporal(self.package, other_q, r)
        _, other_package, _ = compile_text(LOOP.replace("model Pulse", "model Other"))
        with self.assertRaisesRegex(ValueError, "QUERY_BINDING"):
            verify_temporal(other_package, q, r)
        # A biological-state closure alone would miss a self-loop increment.
        contradictory = [guard, [10, self.pulse_a, 0, 0]]
        _, q, r, _ = self.solve(contradictory)
        raw = parse(r, TEMPORAL_RESULT)
        forged = deepcopy(raw)
        forged[5][0][2] = [s for s in forged[5][0][2] if s[2][-1] == 0]
        with self.assertRaisesRegex(ValueError, "CLOSURE_EDGE"):
            verify_temporal(self.package, q, pack(TEMPORAL_RESULT, forged))
        raw[2] = 0
        with self.assertRaisesRegex(ValueError, "VERDICT"):
            verify_temporal(self.package, q, pack(TEMPORAL_RESULT, raw))

    def test_budget_and_case_identity_are_preserved(self):
        _, q, r, decision = self.solve([[10, self.pulse, 5, 2]], limits=[1, 1, 100000, 65536])
        self.assertEqual(decision, [2, 0, 3, []])
        self.assertEqual(verify_temporal(self.package, q, r)[1], {})
        model, package, base = compile_text(LOOP + "initial case default\ninitial case is(Flag, high)\n")
        guard = [10, model.forbidden(["pulse"]), 5, 1]
        _, q, r, each = solve_temporal(package, 1, [[], [guard]], [], LIMITS)
        self.assertEqual(each[:3], [0, 1, 0])
        self.assertEqual(set(verify_temporal(package, q, r)[1]), {dg(cbor(s)) for s in base.start})
        # Each one-step witness fits on its own. Together they need four states.
        body = parse(q, TEMPORAL_QUERY)
        body[4][1] = 3
        forged_query = pack(TEMPORAL_QUERY, body)
        raw = parse(r, TEMPORAL_RESULT)
        raw[1] = dg(forged_query)
        with self.assertRaisesRegex(ValueError, "STATE_BUDGET"):
            verify_temporal(package, forged_query, pack(TEMPORAL_RESULT, raw))

        _, q, r, partial = solve_temporal(package, 0, [[], [guard]], [], LIMITS)
        self.assertEqual(partial[:3], [0, 0, 1])
        raw = parse(r, TEMPORAL_RESULT)
        raw[4] = 3
        with self.assertRaisesRegex(ValueError, "VERDICT"):
            verify_temporal(package, q, pack(TEMPORAL_RESULT, raw))

    def test_case_byte_budget_charges_the_serialized_case(self):
        guard = [10, self.pulse, 5, 2]
        _, _, _, decision = self.solve([guard])
        size = len(cbor(decision[3][0]))
        for budget, verdict in ((size - 1, 2), (size, 0)):
            _, q, r, outcome = self.solve([guard], limits=[1, 50, 2000, budget])
            self.assertEqual(outcome[0], verdict)
            verify_temporal(self.package, q, r)

    def test_rejects_invalid_monitor_inputs(self):
        for invalid in [[[10, [[0, 99]], 5, 1]], [[10, [[3, 1, []]], 5, 1]],
                        [[11, [self.pulse]]], [[10, self.pulse, 0, 2**32 - 1]],
                        [[10, self.pulse, 6, 1]]]:
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "TEMPORAL"):
                self.solve(invalid)
        for op in ("==", "!=", "<=", ">"):
            with self.assertRaisesRegex(ValueError, "TEMPORAL_COUNT_OVERFLOW"):
                compile_text(LOOP + f"query too_large = occurs pulse {op} 4294967295")
        for op in ("<", ">="):
            compile_text(LOOP + f"query boundary = occurs pulse {op} 4294967295")
