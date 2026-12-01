"""Alternative rule sets use fixed initial/target identities; event stories replay original steps."""

import unittest

from author_minimal_supports import minimal_supports
from author_story import event_story, verify_story
from finite import cbor
from molish import check_queries
from molir import STORY, parse, pack, replay_witness
from test_author_properties import EXAMPLES, compile_text


def example(name):
    return (EXAMPLES / f"{name}.mol").read_text(encoding="utf-8")


def supports(compiled, query, rules, **options):
    return minimal_supports(*compiled, (query, *rules), **({"budget": 100_000, "max_checks": 100_000} | options))


class MinimalSupports(unittest.TestCase):
    def test_gate_supports_strict_subsets_original_query_and_empty_set(self):
        compiled = compile_text(example("channel-gating") + "\ninitial case default\ninitial case is(Gate, open)")
        rules = ("open_by_signal", "transit", "open_by_voltage")
        report = supports(compiled, "transported", rules)
        self.assertTrue(report["complete"])
        self.assertEqual(report["backgroundRules"], ["close"])
        self.assertEqual({tuple(r["rules"]) for r in report["sets"]},
                         {("open_by_signal", "transit"), ("transit", "open_by_voltage"), ("transit",)})
        self.assertEqual(len(report["sets"]), 3)
        for item in report["sets"]:
            row = report["evaluations"][item["sufficient"]]
            cid = bytes.fromhex(item["caseId"])
            replay_witness(compiled[1], bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"]), cid)
            for edge in item["withoutMember"]:
                previous = report["evaluations"][edge["evaluation"]]
                self.assertEqual(set(previous["retained"]), set(item["rules"]) - {edge["rule"]})
                self.assertEqual(next(c["verdict"] for c in previous["cases"] if c["caseId"] == item["caseId"]), "NO")
        baseline = supports(compiled, "via_voltage", ("open_by_signal", "close"))
        self.assertEqual(baseline["alreadyDisabled"], ["open_by_signal"])
        self.assertTrue(all(not item["rules"] for item in baseline["sets"]))
        self.assertTrue(all("open_by_signal" in row["disabled"] for row in baseline["evaluations"]))

    def test_parameterized_sumo_is_grounded_on_every_trial(self):
        compiled = compile_text(example("sumo-handoff") +
                                "\nquery product(s: Modifier) = covalent(s, RanGAP1Lys)")
        report = supports(compiled, "product", ("handoff", "conjugate"))
        self.assertEqual({item["binding"]["s"]: item["rules"] for item in report["sets"]},
                         {"SumoA": ["handoff", "conjugate"], "SumoB": ["conjugate"]})
        self.assertTrue(report["complete"])
        self.assertEqual(report["totalBindings"], 2)
        partial = supports(compiled, "product", ("handoff", "conjugate"), budget=2)
        self.assertFalse(partial["complete"])
        self.assertLessEqual(partial["spent"], 2)
        self.assertFalse(partial["sets"])

    def test_insufficient_initial_coverage_and_invalid_requests(self):
        compiled = compile_text(example("channel-gating") + "\ninitial case default\ninitial case is(Gate, open)")
        limited = supports(compiled, "transported", ["transit"], max_initials=1)
        self.assertFalse(limited["complete"])
        self.assertEqual(limited["stop"], "unresolved query")
        for choices in ([], ["typo"], ["transit", "transit"]):
            with self.assertRaises(ValueError):
                supports(compiled, "transported", choices)


class WitnessStories(unittest.TestCase):
    def setUp(self):
        self.model, self.package, engine = compile_text(example("channel-gating"))
        self.report = check_queries(self.model, self.package, engine)

    def story(self, name, step, budget=100_000):
        return event_story(self.model, self.package, self.report, [name, step], budget=budget)

    def check_certificate(self, analysis):
        case, = analysis["cases"]
        output = self.report["queries"][analysis["query"]]
        args = [self.package, bytes.fromhex(output["queryCbor"]), bytes.fromhex(output["resultCbor"])]
        certificate = bytes.fromhex(case["storyCbor"])
        self.assertEqual(verify_story(*args, certificate)["originalGoalSatisfied"], case["originalGoalSatisfied"])
        return args, parse(certificate, STORY)

    def test_same_witness_supports_event_and_full_temporal_goal_differently(self):
        local = self.story("signal_after_transit", 4)
        whole = self.story("signal_after_transit", "goal")
        a, b = local["cases"][0], whole["cases"][0]
        self.assertEqual(a["retainedSteps"], [3, 4])
        self.assertFalse(a["originalGoalSatisfied"])
        self.assertEqual(b["retainedSteps"], [1, 2, 3, 4])
        self.assertTrue(b["originalGoalSatisfied"])
        self.check_certificate(whole)
        args, record = self.check_certificate(local)
        for indices in ([4], [3], [4, 3], [3, 3, 4]):
            with self.assertRaises(ValueError):
                verify_story(*args, pack(STORY, record[:-1] + [indices]))
        with self.assertRaises(ValueError):
            verify_story(*args, pack(STORY, record[:2] + [b"wrong result"] + record[3:]))

    def test_budget_retains_verified_prefix_and_status(self):
        result = self.story("signal_after_transit", 4, budget=1)
        self.assertFalse(result["complete"])
        self.assertEqual(result["checks"], 1)
        self.assertEqual(result["cases"][0]["retainedSteps"], [1, 2, 3, 4])
        self.check_certificate(result)
        self.assertEqual(self.story("transported", 3)["cases"][0]["status"], "no-such-step-on-witness")
        self.assertEqual(self.story("without_opening", 1)["cases"][0]["status"], "no-positive-witness")
        self.check_certificate(self.story("via_voltage", "goal"))
        with self.assertRaises(ValueError):
            self.story("transported", 0)

    def test_event_identity_includes_the_original_counter_effect(self):
        self.model, self.package, engine = compile_text(example("resource-pool"))
        self.report = check_queries(self.model, self.package, engine, all_initials=True)
        analysis = self.story("complete", 2)
        cases = {row["status"]: row for row in analysis["cases"]}
        self.assertEqual(cases["no-such-step-on-witness"]["sourceLength"], 1)
        retained = cases["verified"]
        self.assertEqual(retained["retainedSteps"], [1, 2])
        output = self.report["queries"]["complete"]
        args = self.package, bytes.fromhex(output["queryCbor"]), bytes.fromhex(output["resultCbor"])
        record = parse(bytes.fromhex(retained["storyCbor"]), STORY)
        # The same bound rule can fire in the initial state, with a different count update.
        with self.assertRaises(ValueError):
            verify_story(*args, pack(STORY, record[:-1] + [[2]]))
