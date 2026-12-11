"""Formal scope, candidate sensitivity and case-specific evidence must remain distinct."""

import unittest
from copy import deepcopy

from author_dependencies import dependency_lines, dependency_report
from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


def example(name):
    return (EXAMPLES / (name + ".mol")).read_text(encoding="utf-8")


class DependencyTests(unittest.TestCase):
    def test_contexts_rules_facts_and_unchanged_witness(self):
        compiled = compile_text(example("assembly-context") + """
claim Review literature mentions entity Alpha
claim Review observation supports rule recruit when is(Medium, neutral)
""")
        raw = check_queries(*compiled)
        original = deepcopy(raw)
        details = dependency_report(*compiled, raw, "transfer")
        self.assertEqual(raw, original)
        self.assertEqual(details, dependency_report(*compiled, check_queries(*compiled, explain=True), "transfer"))
        self.assertTrue(details["complete"])
        self.assertEqual(details["quantifier"], "each")
        for case in details["cases"]:
            proof = case["proof"]
            self.assertEqual(proof["witnessRules"], ["release", "recruit"])
            self.assertIn("member(Alpha, C1)", proof["initialConditions"])
            self.assertEqual(proof["staticConditions"], ["compatible(Alpha, C2)"])
            self.assertIn("Alpha", [ref["target"].get("entity") for ref in case["evidence"]])
            stances = [c["stance"] for c in case["evidence"] if "relation" in c["target"]]
            neutral = case["context"]["Medium"] == "neutral"
            self.assertEqual(stances, ["supports"] if neutral else ["opposes"])
            assumptions = {a["subject"]: a["basis"] for a in case["assumptions"]}
            self.assertEqual(assumptions["release"], "assumption")
            self.assertEqual("recruit" in assumptions, not neutral)
            self.assertEqual(assumptions["compatible(Alpha, C2)"], "assumption" if neutral else "author-declared")
        output = "\n".join(dependency_lines("transfer", details, ["dependencies", "assumptions", "evidence"]))
        self.assertIn("release -> recruit", output)
        self.assertIn("opposes fact compatible(Alpha, C2)", output)

    def test_unchecked_cases_never_inherit_a_proof(self):
        compiled = compile_text(example("assembly-context"))
        report = check_queries(*compiled, max_initials=1)
        details = dependency_report(*compiled, report, "transfer")
        self.assertFalse(details["complete"])
        self.assertEqual([c["status"] for c in details["cases"]], ["YES", "UNKNOWN"])
        skipped = details["cases"][1]
        self.assertIsNone(skipped["proof"])
        self.assertEqual(skipped["evidence"], [])
        self.assertIn("no proof", "\n".join(dependency_lines("transfer", details, "dependencies")))
        with self.assertRaisesRegex(ValueError, "unknown dependency"):
            dependency_report(*compiled, report, "missing")
        with self.assertRaisesRegex(ValueError, "binding mismatch"):
            dependency_report(*compiled, {**report, "modelDigest": ""}, "transfer")

    def test_static_goal_no_event_and_scope_of_invariant_violation(self):
        compiled = compile_text(example("reversible-assembly") + """
query direct = compatible(Alpha, C2)
invariant bad = not (member(Alpha, C2))
""")
        report = check_queries(*compiled)
        direct = dependency_report(*compiled, report, "direct")["cases"][0]
        self.assertEqual(direct["proof"]["steps"], [])
        self.assertEqual([c["stance"] for c in direct["evidence"]], ["supports", "opposes"])
        held = dependency_report(*compiled, report, "held")
        self.assertEqual(held["verdict"], "NO")
        self.assertEqual(held["disabled"], ["release(Alpha, C1)"])
        self.assertNotIn("witnessRules", held["cases"][0]["proof"])
        key = dependency_report(*compiled, report, "unique_complex")
        self.assertEqual(key["verdict"], "PASS")
        self.assertEqual(key["cases"][0]["proof"]["kind"], "keyConflict")
        bad = dependency_report(*compiled, report, "bad")
        self.assertEqual(bad["verdict"], "FAIL")
        self.assertEqual(bad["cases"][0]["violationVerdict"], "YES")
        self.assertEqual(bad["cases"][0]["proof"]["kind"], "counterexample")

    def test_witness_usage_separate_from_interventions_and_af(self):
        compiled = compile_text(example("channel-gating"))
        targets = ["transported", "guaranteed_without_close", "without_opening"]
        candidates = ["transported", "open_by_signal", "open_by_voltage"]
        report = check_queries(*compiled, eventual=targets, minimal_supports=[candidates], minimal_blocks=[candidates])
        reach = dependency_report(*compiled, report, "transported")
        self.assertEqual(reach["cases"][0]["proof"]["witnessRules"], ["open_by_signal", "transit"])
        enough, blocks = reach["mechanismAnalyses"]
        self.assertEqual([row["rules"] for row in enough["sets"]], [["open_by_signal"], ["open_by_voltage"]])
        self.assertEqual(blocks["sets"], [{"rules": candidates[1:]}])
        chain = dependency_report(*compiled, report, "without_opening")
        self.assertIn("blocked:", "\n".join(dependency_lines("without_opening", chain, "dependencies")))
        history = dependency_report(*compiled, report, "signal_after_transit")
        goals = history["cases"][0]["proof"]["goalConditions"]
        self.assertTrue(any(g["basis"] == "event sequence" for g in goals))
        compiled[0].inevitable = targets
        for target, kind in zip(targets, ("cycle", "rank", "deadlock")):
            item = dependency_report(*compiled, report, target)
            self.assertEqual(item["cases"][0]["proof"]["kind"], kind)
            self.assertTrue(list(dependency_lines(target, item, "dependencies")))

    def test_conservation_and_full_closure_are_not_paths(self):
        compiled = compile_text(example("dimerization"))
        for explicit, kind in ((False, "conservation"), (True, "closure")):
            report = check_queries(*compiled, closure_only=explicit)
            item = dependency_report(*compiled, report, "conserved")
            proof = item["cases"][0]["proof"]
            self.assertEqual(proof["kind"], kind)
            self.assertEqual(proof["checkedRules"], ["join", "split"])
            self.assertNotIn("witnessRules", proof)

    def test_grouped_property_keeps_secondary_counterexample(self):
        compiled = compile_text(example("dimerization") + "\nalways combined = Mono + 2 * Dimer == 32 & Dimer == 0\n")
        item = dependency_report(*compiled, check_queries(*compiled), "combined")
        self.assertEqual(item["verdict"], "FAIL")
        one, two = item["cases"][0]["parts"].values()
        self.assertEqual((one["status"], two["status"]), ("PASS", "FAIL"))
        self.assertEqual(two["proof"]["witnessRules"], ["join"])
        self.assertIn("combined.2: counterexample", "\n".join(dependency_lines("combined", item, "dependencies")))

    def test_induction_and_transitive_derivation_do_not_render_as_events(self):
        symbolic = compile_text(example("inductive-processing"))
        theorem = dependency_report(*symbolic, check_queries(*symbolic), "progress")
        self.assertEqual(theorem["kind"], "theorem")
        self.assertEqual(len(theorem["cases"]), 2)
        self.assertEqual(theorem["cases"][0]["proof"]["checkedRules"], ["process"])
        compiled = compile_text(example("compartment-transfer") + """
lemma upper_bound = NB + ND <= 32 by linear using conserved
possible split33 = NB >= 17 & ND >= 16
""")
        report = check_queries(*compiled)
        lemma = dependency_report(*compiled, report, "upper_bound")
        self.assertEqual(lemma["verdict"], "PASS")
        self.assertEqual(lemma["cases"][0]["proof"]["premises"], ["conserved"])
        item = dependency_report(*compiled, report, "split33")
        self.assertEqual(item["verdict"], "NO")
        self.assertIn("conserved", item["cases"][0]["proof"]["premises"])
        self.assertIn("target: NB >= 17, ND >= 16", "\n".join(dependency_lines("split33", item, "dependencies")))
