"""Acceptance cases involving object identity, projection and initial-case reports."""

import unittest

from author import compile_file
from molish import check_queries
from molish04 import replay_witness
from test_author_properties import EXAMPLES, compile_text


class IdentityWorkflows(unittest.TestCase):
    def test_sumo_binding_and_verified_steps_survive_intervention_comparison(self):
        compiled = compile_file(EXAMPLES / "sumo-handoff.mol")
        report = check_queries(*compiled, explain=True, binding_targets=["paired"],
                               comparisons=[("paired", "paired_without_A")])
        row = report["queries"]["paired"]
        self.assertEqual(row["targetBinding"], {"s": "SumoA", "e": "Ubc9A"})
        self.assertEqual(row["bindingsAtEnd"]["matches"], [row["targetBinding"]])
        steps = next(c["matchingSteps"] for c in row["goalConditions"] if c["basis"] == "event sequence")
        self.assertEqual([row["events"][step - 1]["binding"] for step in steps], [["SumoA", "Ubc9A"]] * 2)
        self.assertEqual(report["comparisons"][0]["verdicts"], ["YES", "NO"])
        self.assertEqual(report["queries"]["B_after_other_handoff"]["verdict"], "YES")
        _, replay, _, binding = replay_witness(compiled[1], bytes.fromhex(row["queryCbor"]),
                                               bytes.fromhex(row["resultCbor"]), bytes.fromhex(report["caseId"]))
        self.assertEqual([r[1] for r in replay], [binding, binding])

    def test_other_client_can_enable_a_repeat_in_the_full_model(self):
        source = (EXAMPLES / "calnexin-cycle.mol").read_text().split("\nquery ", 1)[0]
        source += """
rule rescue(q: Client) when q != P1 & is(Shape, q, native) -> set(Glycan, P1, mono)
query reentry = occurs engage(P1) >= 2 without reglucosylate
"""
        row = check_queries(*compile_text(source), explain=True)["queries"]["reentry"]
        self.assertEqual(row["verdict"], "YES")
        self.assertIn(("rescue", ["P2"]), [(e["rule"], e["binding"]) for e in row["events"]])
        self.assertEqual(row["goalConditions"][0]["count"], 2)

    def test_mixed_iron_control_finds_the_incorrect_binding_site(self):
        source = (EXAMPLES / "iron-response-elements.mol").read_text().replace(
            "rule degrade_tfr when is(Occupancy, TfR1_3primeIREs, free)",
            "rule degrade_tfr when is(Occupancy, Ferritin_5primeIRE, free)")
        report = check_queries(*compile_text(source), all_initials=True)
        cases = report["invariants"]["protected_tfr"]["violation"]["cases"]
        self.assertEqual(len(cases), 3)
        bad, = [row for row in cases if row["verdict"] == "YES"]
        states = bad["frames"][0]["states"]
        self.assertEqual(states["Occupancy(Ferritin_5primeIRE)"], "free")
        self.assertEqual(states["Occupancy(TfR1_3primeIREs)"], "IRP_bound")
        self.assertEqual([e["rule"] for e in bad["events"]], ["degrade_tfr"])
