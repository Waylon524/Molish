"""Independent checks on the v1.0 event-history records."""

import unittest

from author_temporal import solve_temporal, verify_temporal
from finite import cbor
from molir import TEMPORAL_QUERY, TEMPORAL_RESULT, dg, pack, parse, replay_witness, verify_closure, verify_query
from test_author_properties import compile_text


class EventCertificateTests(unittest.TestCase):
    def setUp(self):
        model, self.package, self.base = compile_text("""model Switch
entities Protein = A, B
state Form of Protein = low, high
rule up(p: Protein) when is(Form, p, low) -> set(Form, p, high)
rule down(p: Protein) when is(Form, p, high) -> set(Form, p, low)
rule tick when is(Form, A, high) -> set(Form, A, high)
query source(p: Protein) = is(Form, p, high) & sequence up(p) then down(p)
""")
        target, _ = model.queries["source"]
        self.sorts, guards = target
        self.high, order = [model.wire_guard(g) for g in guards]
        self.up, self.down = order[1]
        self.whole = model.forbidden(["up"])
        self.fixed = model.forbidden(["up(A)"])
        self.tick = model.forbidden(["tick"])
        self.identity = dg(cbor(self.base.start[0]))
        self.limits = [1, 1024, 100000, 65536]

    def solve(self, sorts, guards, *, forbid=(), limits=None):
        return solve_temporal(self.package, 0, [sorts, guards], list(forbid),
                              limits or self.limits, compact=True)

    def test_prestate_is_sampled_on_actual_transition_with_its_bound_parameters(self):
        lo = [3, *self.high[1:]]
        good = [13, self.up, [lo], 5, 2]
        engine, query, proof, outcome = self.solve(self.sorts, [good])
        self.assertEqual(verify_query(self.package, query)[2][1], [good])
        self.assertEqual(outcome[0], 0)
        _, events, _, which = replay_witness(self.package, query, proof, self.identity)
        self.assertEqual(len(events), 3)
        self.assertTrue(all(e[1] == which for e in events))
        self.assertEqual(engine.caps, [2])
        # A real up writes high, but it cannot execute on a protein already high.
        impossible = [13, self.up, [self.high], 5, 1]
        _, q, p, no = self.solve(self.sorts, [impossible, [10, self.down, 5, 1]])
        self.assertEqual(no[0], 1)
        self.assertEqual(no[3][0][1], 1)
        self.assertTrue(verify_closure(self.package, q, p, self.identity))

        # Switching the binding from the observed protein to the other invalidates the witness.
        raw = parse(proof, TEMPORAL_RESULT)
        raw[5][0][2][1] = [3 - which[0]]
        with self.assertRaisesRegex(ValueError, "GOAL"):
            verify_temporal(self.package, query, pack(TEMPORAL_RESULT, raw))

    def test_latest_overlapping_selectors_none_and_ignored_events(self):
        guards = [[14, [self.whole, self.fixed], n] for n in (0, 1, 2)]
        engine, q, p, no = self.solve([], guards)
        self.assertEqual(no[0], 1)
        self.assertTrue(verify_closure(self.package, q, p, self.identity))
        start = engine.start[0]
        def truth(s):
            return [engine.guards(s, [g], []) for g in guards]
        self.assertEqual(truth(start), [True, False, False])
        up, tick = self.whole[0][1], self.tick[0][1]
        state, _ = engine.step(start, up, [1])
        self.assertEqual(truth(state), [False, True, True])
        state, _ = engine.step(state, tick, [])
        self.assertEqual(truth(state), [False, True, True])
        state, _ = engine.step(state, up, [2])
        self.assertEqual(truth(state), [False, True, False])

        # A closure which keeps only biological states without their latest bits is invalid.
        erased = parse(p, TEMPORAL_RESULT)
        erased[5][0][2] = [s for s in erased[5][0][2] if not any(s[2])]
        with self.assertRaisesRegex(ValueError, "CLOSURE_EDGE"):
            verify_temporal(self.package, q, pack(TEMPORAL_RESULT, erased))

    def test_latest_bound_and_filtered_count_share_individual_identity(self):
        last = [14, [self.up, self.down], 2]
        count = [13, self.down, [self.high], 5, 1]
        engine, query, proof, result = self.solve(self.sorts, [last, count, [11, [self.up, self.down]]])
        self.assertEqual(result[0], 0)
        _, events, _, which = replay_witness(self.package, query, proof, self.identity)
        self.assertEqual([event[1] for event in events], [which, which])
        state = engine.start[0]
        for r, args, _ in events:
            state, _ = engine.step(state, r, args)
        other = [3 - which[0]]
        self.assertFalse(engine.guards(state, [last], other))
        self.assertTrue(engine.guards(state, [last], which))
        # An up for the other protein preserves the original protein's latest down.
        state, _ = engine.step(state, self.whole[0][1], other)
        self.assertTrue(engine.guards(state, [last], which))
        _, q, p, blocked = self.solve(self.sorts, [last], forbid=[*self.whole])
        self.assertEqual(blocked[0], 1)
        verify_closure(self.package, q, p, self.identity)

    def test_wire_scope_version_guards_and_budget(self):
        for guard in ([13, self.up, [[10, self.up, 5, 1]], 5, 1],
                      [13, self.whole, [self.high], 5, 1], [13, self.up, [[0, 99, 3]], 5, 1],
                      [14, [self.up, self.tick], 1], [14, [self.up], 2]):
            with self.subTest(guard=guard), self.assertRaises(ValueError):
                self.solve(self.sorts, [guard])
        _, q, p, incomplete = self.solve([], [[14, [self.whole], 1]], limits=[1, 1, 100, 65536])
        self.assertEqual(incomplete[0], 2)
        self.assertFalse(verify_temporal(self.package, q, p)[1])
        body = parse(q, TEMPORAL_QUERY)
        with self.assertRaisesRegex(ValueError, "temporal condition|ENVELOPE"):
            verify_query(self.package, pack(1, body))
