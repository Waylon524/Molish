"""A projected NO requires a simulation, complete binding coverage and a checked closure."""

from pathlib import Path
import unittest

from author_temporal import solve_temporal, verify_temporal
from finite import cbor
from molir import TEMPORAL_QUERY, TEMPORAL_RESULT, dg, pack, parse
from test_author_properties import compile_text


MODEL = """model Capture
entities Client = A, B
state Form of Client = free, spent
rule take(p: Client) when is(Form, p, free) -> set(Form, p, spent)
"""

LIMITS = [4, 1024, 100000, 65536]
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "author"


def solve(source, query, *, compact=True, limits=LIMITS):
    m, package, _ = compile_text(source + "\nquery seen = " + query)
    target, bans = m.queries["seen"]
    goal = [target[0], [m.wire_guard(g) for g in target[1]]]
    stats = {}
    _, q, r, decision = solve_temporal(package, 0, goal, m.forbidden(bans), limits, stats=stats, compact=compact)
    checked = verify_temporal(package, q, r)[1]
    return package, q, r, decision, list(checked.values()), stats


class LocalTemporalProofTests(unittest.TestCase):
    def test_eight_clients_fixed_and_quantified_certificates(self):
        source = (EXAMPLES / "calnexin-cycle.mol").read_text().split("query twice =")[0]
        source = source.replace("Client = P1, P2", "Client = " + ", ".join(f"P{i}" for i in range(1, 9)))
        goal = "occurs engage(P1) >= 2 without reglucosylate"
        package, q, r, _, [(kind, detail)], stats = solve(source, goal)
        self.assertEqual((kind, detail["closureSize"], stats["states"]), (6, 5, 5))
        baseline = solve(source, goal, compact=False)
        self.assertEqual((baseline[0], baseline[1], baseline[3][0]), (package, q, 2))
        body = parse(r, TEMPORAL_RESULT)
        with self.assertRaisesRegex(ValueError, "ENVELOPE"):
            verify_temporal(package, q, pack(2, body))
        source += "\nquery rebound(p: Client) = occurs engage(p) >= 2\n"
        _, aq, ar, _, [(akind, detail)], _ = solve(source, "rebound without reglucosylate")
        self.assertEqual(akind, 6)
        self.assertEqual([s["binding"] for s in detail["slices"]], [[i] for i in range(1, 9)])
        self.assertEqual(detail["closureSize"], 40)
        missing = parse(ar, TEMPORAL_RESULT)
        missing[5][0][2].pop()
        with self.assertRaisesRegex(ValueError, "LOCAL_BINDING_COVERAGE"):
            verify_temporal(package, aq, pack(TEMPORAL_RESULT, missing))
        incomplete = parse(r, TEMPORAL_RESULT)
        incomplete[5][0][2][0].pop()
        with self.assertRaisesRegex(ValueError, "CLOSURE_"):
            verify_temporal(package, q, pack(TEMPORAL_RESULT, incomplete))

    def test_an_erased_event_must_stutter_and_hidden_positive_reads_are_unsafe(self):
        query = "occurs take(A) >= 2"
        _, _, baseline, _, [(kind, _)], _ = solve(MODEL, query)
        self.assertEqual(kind, 6)
        for extra in (
                # Taking A twice now needs B to reset A.
                "rule rescue(p: Client) when is(Form, p, free) -> set(Form, A, free)",
                # A visible action reads a fact that would disappear on projection.
                "initial is(Form, B, spent)\nrule rescue when is(Form, B, spent) -> set(Form, A, free)"):
            with self.subTest(extra=extra):
                p, q, _, decision, _, _ = solve(MODEL + extra, query)
                self.assertEqual(decision[0], 0)
                forged = parse(baseline, TEMPORAL_RESULT)
                forged[:2] = [dg(p), dg(q)]
                forged[5][0][0] = decision[3][0][0]
                with self.assertRaisesRegex(ValueError, "LOCAL_SIMULATION"):
                    verify_temporal(p, q, pack(TEMPORAL_RESULT, forged))

    def test_spurious_abstract_positive_and_small_budgets_fall_back(self):
        source = """model Held
entities Client = A, B
entities Site = Seat
dynamic held(Site, Client) key(1)
initial held(Seat, B)
rule take(p: Client) when none held(Seat, _) -> add held(Seat, p)
"""
        _, _, _, result, [(kind, _)], _ = solve(source, "occurs take(A) >= 1")
        self.assertEqual((result[0], kind), (1, 1))
        _, _, _, result, _, stats = solve(MODEL, "occurs take(A) >= 2", limits=[1, 1, 1, 4096])
        self.assertEqual((result[0], stats["states"], stats["checks"]), (2, 1, 1))
        _, _, _, result, _, stats = solve(MODEL, "occurs take(A) == 0", limits=[1, 1, 1, 4096])
        self.assertEqual((result[0], stats["states"], stats["checks"]), (0, 1, 1))

    def test_rebind_budget_does_not_bypass_verified_slice_checks(self):
        p, q, r, _, [(kind, detail)], _ = solve(MODEL, "occurs take(A) >= 2")
        self.assertEqual(kind, 6)
        for index, minimum, error in [(1, detail["closureSize"], "STATE_BUDGET"),
                                      (2, detail["checks"], "CHECK_BUDGET")]:
            qb = parse(q, TEMPORAL_QUERY)
            qb[4][index] = minimum - 1
            altered = pack(TEMPORAL_QUERY, qb)
            raw = parse(r, TEMPORAL_RESULT)
            raw[1] = dg(altered)
            with self.assertRaisesRegex(ValueError, error):
                verify_temporal(p, altered, pack(TEMPORAL_RESULT, raw))

    def test_oversized_local_evidence_can_fall_back_to_a_smaller_full_closure(self):
        names = [f"P{i}" for i in range(8)]
        source = MODEL.replace("A, B", ", ".join(names))
        source += "initial " + " & ".join(f"is(Form, {p}, spent)" for p in names) + "\n"
        source += "rule unused(p: Client) when is(Form, p, free) -> set(Form, p, spent)\n"
        source += "query any_taker(p: Client) = occurs take(p) >= 1\n"
        query = "any_taker without unused"
        ordinary = solve(source, query, compact=False)[3][3][0]
        local = solve(source, query)[3][3][0]
        self.assertGreater(len(cbor(local)), len(cbor(ordinary)))
        limited = solve(source, query, limits=[1, 1024, 100000, len(cbor(ordinary))])
        self.assertEqual(limited[3][3], [ordinary])
