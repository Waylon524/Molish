"""Finite histories at the author, projection and replay entry points."""

import unittest

from author import compile_file
from molish import check_queries
from molish04 import replay_witness
from test_author_properties import EXAMPLES, compile_text


class AuthorTemporalTests(unittest.TestCase):
    def test_origin_relicensing_is_a_verified_history_on_the_original_model(self):
        source = (EXAMPLES / "replication-origin-licensing.mol").read_text()
        altered = source.replace("when is(Phase, G1) & is(License, empty)", "when is(License, empty)")
        model, package, engine = compile_text(altered)
        self.assertEqual(compile_text(altered.split("query ready")[0])[1], package)
        report = check_queries(model, package, engine, explain=True,
                               observations=[("at_most_once", "License")],
                               comparisons=[("initiated", "without_loading")])
        self.assertEqual(report["comparisons"][0]["verdicts"], ["YES", "NO"])
        result = report["invariants"]["at_most_once"]
        self.assertEqual(result["status"], "FAIL")
        violation = result["violation"]
        states, _, _, _ = replay_witness(package, bytes.fromhex(violation["queryCbor"]),
                                         bytes.fromhex(violation["resultCbor"]), bytes.fromhex(report["caseId"]))
        self.assertTrue(all(len(state[2]) == 0 for state in states))
        self.assertEqual(violation["goalConditions"][0]["matchingSteps"], [3, 5])
        self.assertEqual(violation["goalConditions"][0]["sinceStep"], 5)
        self.assertEqual(violation["observations"][0]["steps"][-1]["rule"], "fire")

    def test_specialized_events_support_projection_bindings_and_comparison(self):
        source = (EXAMPLES / "kinesin.mol").read_text() + """
query carried(h: Head) = bound(h, S2) & sequence lift(HeadA, HeadB, S0, S1, S2) then land
query blocked = carried without land(HeadA, HeadB, S1, S2)
"""
        report = check_queries(*compile_text(source), explain=True, contact_views=["carried"],
                               binding_targets=["carried"], comparisons=[("carried", "blocked")])
        row = report["queries"]["carried"]
        self.assertEqual(row["bindingsAtEnd"]["matches"], [{"h": "HeadA"}])
        self.assertEqual(row["goalConditions"][-1]["matchingSteps"], [1, 2])
        self.assertEqual(row["projection"]["goal"]["retained"], ["bound(h, S2)"])
        self.assertEqual(row["projection"]["goal"]["omitted"], [row["goalConditions"][-1]["test"]])
        self.assertEqual(report["queries"]["blocked"]["closureConditions"]["unit"], "history-state-binding")
        self.assertEqual(report["comparisons"][0]["verdicts"], ["YES", "NO"])

    def test_splicing_distinguishes_order_from_a_missing_prerequisite(self):
        path = EXAMPLES / "pre-mrna-splicing.mol"
        report = check_queries(*compile_file(path), explain=True)
        self.assertEqual(report["queries"]["both_steps"]["goalConditions"][-1]["matchingSteps"], [1, 2])
        self.assertEqual(report["queries"]["repeated_branch"]["verdict"], "NO")
        self.assertEqual(report["invariants"]["ligation_needs_branch"]["status"], "PASS")
        # Allow the second step to fire before branching by skipping the two premises
        # and the competing attachment of the exon oxygen.
        altered = path.read_text().replace(
            "none linkage(Exon1O3, _) & linkage(BranchAO2, IntronP5) & linkage(IntronO3, Exon2P5) ->",
            "linkage(IntronO3, Exon2P5) -> remove linkage(Exon1O3, IntronP5) &")
        failed = check_queries(*compile_text(altered))["invariants"]["ligation_needs_branch"]
        self.assertEqual(failed["status"], "FAIL")
        self.assertEqual([event["rule"] for event in failed["violation"]["events"]], ["ligate"])
