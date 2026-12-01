"""Measured intervention sets reuse the existing model, query and proofs."""

import unittest

from molish import check_queries
from molish04 import replay_witness, verify_closure
from test_author_properties import compile_text, EXAMPLES


def example(name):
    return (EXAMPLES / f"{name}.mol").read_text(encoding="utf-8")


def sets(analysis):
    return {frozenset(item["rules"]) for item in analysis["sets"]}


class MinimalBlockTests(unittest.TestCase):
    def test_atp_certificates_and_recovery(self):
        compiled = compile_text(example("adenylate-buffering"))
        plain = check_queries(*compiled)
        report = check_queries(*compiled, minimal_blocks=[("restored", "ck", "ak")])
        self.assertNotIn("minimalBlocks", plain)
        for key in plain:
            self.assertEqual(plain[key], report[key])
        analysis, = report["minimalBlocks"]
        self.assertTrue(analysis["complete"])
        self.assertEqual(sets(analysis), {frozenset(["ck", "ak"])})
        self.assertEqual(analysis["spent"], analysis["considered"] + analysis["checks"])
        self.assertEqual(analysis["considered"], 4)
        case_id = bytes.fromhex(report["caseId"])
        item, = analysis["sets"]
        row = analysis["evaluations"][item["blocked"]]
        closure = verify_closure(compiled[1], bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"]), case_id)
        self.assertEqual(len(closure), 1)
        for entry in item["restored"]:
            row = analysis["evaluations"][entry["evaluation"]]
            _, events, _, _ = replay_witness(compiled[1], bytes.fromhex(row["queryCbor"]),
                                             bytes.fromhex(row["resultCbor"]), case_id)
            self.assertEqual(row["disabled"], [r for r in item["rules"] if r != entry["rule"]])
            self.assertEqual(row["cases"][0]["events"][0]["rule"], entry["rule"])
            self.assertEqual(len(events), 1)

    def test_quantifier_changes_minimality_and_keeps_base_interventions(self):
        source = example("channel-gating") + """
initial case default
initial case is(Gate, open)
query each all_starts = passed(I, C)
query preblocked = passed(I, C) without open_by_signal(), open_by_voltage
"""
        compiled = compile_text(source)
        choices = ("open_by_signal", "open_by_voltage", "transit")
        report = check_queries(*compiled, minimal_blocks=[(q, *choices) for q in
                               ("transported", "all_starts", "preblocked")])
        any_start, each_start, restricted = report["minimalBlocks"]
        self.assertEqual(sets(any_start), {frozenset(["transit"])})
        self.assertEqual(sets(each_start), {frozenset(["transit"]), frozenset(choices[:2])})
        self.assertEqual((any_start["quantifier"], each_start["quantifier"]), ("any", "each"))
        # The single closed initial state suffices to refute the each query.
        pair = next(s for s in each_start["sets"] if len(s["rules"]) == 2)
        blocked = each_start["evaluations"][pair["blocked"]]
        self.assertTrue(any(case["verdict"] == "NO" and case["caseId"] for case in blocked["cases"]))
        self.assertEqual(restricted["alreadyDisabled"], list(choices[:2]))
        self.assertEqual(sets(restricted), {frozenset(["transit"])})
        self.assertTrue(all(set(restricted["baselineDisabled"]) <= set(ev["disabled"])
                            for ev in restricted["evaluations"]))

    def test_budgets_and_size_limit_do_not_certify_unchecked_sets(self):
        compiled = compile_text(example("adenylate-buffering"))
        req = [("restored", "ck", "ak")]
        limited, = check_queries(*compiled, minimal_blocks=req, block_max_size=1)["minimalBlocks"]
        self.assertTrue(limited["complete"] and limited["sizeLimited"])
        self.assertEqual(limited["sets"], [])
        scope_zero, = check_queries(*compiled, minimal_blocks=req, block_max_size=0)["minimalBlocks"]
        self.assertTrue(scope_zero["complete"] and scope_zero["sizeLimited"])
        self.assertEqual(len(scope_zero["evaluations"]), 1)
        short, = check_queries(*compiled, minimal_blocks=req, analysis_budget=5)["minimalBlocks"]
        self.assertEqual((short["complete"], short["stop"], short["spent"]), (False, "analysis budget", 5))
        partial, = check_queries(*compiled, minimal_blocks=req, max_checks=3)["minimalBlocks"]
        self.assertEqual([r["verdict"] for r in partial["evaluations"]], ["YES", "UNKNOWN", "YES", "NO"])
        self.assertFalse(partial["complete"])
        self.assertEqual(sets(partial), set())
        dead, = check_queries(*compiled, minimal_blocks=[("without_both", "ak")])["minimalBlocks"]
        self.assertEqual((dead["complete"], dead["stop"], dead["sets"]), (True, "already-unreachable", []))

    def test_invalid_candidate_and_query_requests(self):
        compiled = compile_text(example("adenylate-buffering"))
        for request in (("adenylates", "ak"), ("restored",), ("restored", "ak", "ak"), ("restored", "missing")):
            with self.subTest(request=request), self.assertRaises(ValueError):
                check_queries(*compiled, minimal_blocks=[request])

    def test_minimal_triple_and_independent_singleton(self):
        compiled = compile_text(example("channel-gating") + """
rule open_by_pressure when is(Gate, closed) -> set(Gate, open)
query transfer_history = occurs transit(I) >= 1
""")
        opening = ("open_by_signal", "open_by_voltage", "open_by_pressure")
        analysis, = check_queries(*compiled, minimal_blocks=[("transfer_history", *opening, "transit")])["minimalBlocks"]
        self.assertEqual(sets(analysis), {frozenset(opening), frozenset(["transit"])})
        self.assertTrue(analysis["complete"])
        self.assertEqual(len(analysis["evaluations"]), 9)


if __name__ == "__main__":
    unittest.main()
