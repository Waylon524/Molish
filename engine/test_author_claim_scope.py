"""Conditional citations refer to the read-only context of a verified initial case."""

import unittest

from molish import check_queries
from molish04 import parse, snapshot
from test_author_properties import EXAMPLES, compile_text


SOURCE = (EXAMPLES / "assembly-context.mol").read_text()


class ClaimScopeTests(unittest.TestCase):
    def test_explanation_and_graph_snapshot_use_same_context(self):
        model, package, engine = compile_text(SOURCE)
        plain = check_queries(model, package, engine)
        report = check_queries(model, package, engine, explain=True)
        query = report["queries"]["transfer"]
        self.assertEqual(query["verdict"], "YES")
        self.assertTrue(query["allInitialsProved"])
        for field in ("queryCbor", "resultCbor", "stats"):
            self.assertEqual(query[field], plain["queries"]["transfer"][field])
        self.assertEqual([c.get("when") for c in report["claims"]],
                         [{"Medium": "neutral"}, {"Medium": "acidic"}, None])
        unscoped = SOURCE.replace(" when is(Medium, neutral)", "").replace(" when is(Medium, acidic)", "")
        reference = check_queries(*compile_text(unscoped))["queries"]["transfer"]["cases"]
        self.assertEqual(len(reference), len(query["cases"]))
        for case, expected in zip(query["cases"], reference):
            with self.subTest(context=case["claimContext"]):
                self.assertEqual(case["caseId"], expected["caseId"])
                self.assertEqual(case["frames"], expected["frames"])
                self.assertEqual([{k: v for k, v in event.items() if k != "explanation"} for event in case["events"]],
                                 expected["events"])
                release, recruit = [ev["explanation"] for ev in case["events"]]
                self.assertEqual([(c["source"], c["stance"]) for c in release["ruleClaims"]], [("Notes", "supports")])
                fact, = next(g["factClaims"] for g in recruit["conditions"] if g["test"] == "compatible(Alpha, C2)")
                medium = case["frames"][0]["states"]["Medium"]
                self.assertEqual(case["claimContext"], {"Medium": medium})
                wanted = {"neutral": ("Notes", "supports"), "acidic": ("Review", "opposes")}
                self.assertEqual((fact["source"], fact["stance"]), wanted[medium])
                for step in range(len(case["frames"])):
                    raw = snapshot(package, bytes.fromhex(query["queryCbor"]), bytes.fromhex(query["resultCbor"]),
                                   bytes.fromhex(case["caseId"]), step)
                    ids = parse(raw, 5)[-1]
                    self.assertEqual(ids, case["applicableClaimIds"])
                    self.assertEqual({c["id"] for c in report["claims"] if c["id"] in ids},
                                     {fact["id"], release["ruleClaims"][0]["id"]})

    def test_conjunctions_and_claim_targets(self):
        source = SOURCE + """
state Phase of Sample readonly = early, late
claim Notes observation mentions rule release when is(Phase, early) & is(Medium, acidic)
claim Notes observation opposes fact compatible(Alpha,C2) when is(Phase, early) & is(Medium, neutral)
claim Review assumption mentions entity Alpha when is(Phase, late)
query each permitted = compatible(Alpha,C2)
"""
        model, package, engine = compile_text(source)
        equivalent = source + "\nclaim Notes observation mentions rule release when is(Medium, acidic) & is(Phase, early) & is(Phase, early)"
        self.assertEqual(compile_text(equivalent)[1], package)
        report = check_queries(model, package, engine, explain=True)
        mentioned_entity = report["claims"][-1]["id"]
        for case in report["queries"]["permitted"]["cases"]:
            self.assertEqual(case["events"], [])
            self.assertNotIn(mentioned_entity, case["applicableClaimIds"])
            goal, = case["goalConditions"]
            if case["claimContext"]["Medium"] == "neutral":
                self.assertEqual([c["stance"] for c in goal["factClaims"]], ["supports", "opposes"])
            else:
                self.assertEqual([c["source"] for c in goal["factClaims"]], ["Review"])
        for case in report["queries"]["transfer"]["cases"]:
            stances = [c["stance"] for c in case["events"][0]["explanation"]["ruleClaims"]]
            self.assertEqual(stances, ["supports", "mentions"] if case["claimContext"]["Medium"] == "acidic" else ["supports"])

    def test_readonly_initial_state_and_invalid_scopes(self):
        cases = [
            ("rule change when is(Medium, neutral) -> set(Medium, acidic)", "read-only state Medium"),
            ("template change(x: entity) when is(Medium, neutral) -> set(Medium, neutral)", "read-only state Medium"),
            ("state GroupMode of Complex readonly = a, b", "single entity"),
            ("state Level of Sample = low, high\nclaim Notes observation mentions entity Alpha when is(Level, low)", "readonly_state"),
            ("claim Notes observation mentions entity Alpha when is(Medium, missing)", "unknown value"),
            ("claim Notes observation mentions entity Alpha when is(Medium, neutral) & is(Medium, acidic)", "conflicting"),
            ("claim Notes observation mentions entity Alpha when compatible(Alpha,C1)", "readonly_state"),
        ]
        for line, error in cases:
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, error):
                compile_text(SOURCE + "\n" + line)
        model, package, engine = compile_text(SOURCE + "\nquery each same = is(Medium, neutral)")
        self.assertEqual(engine.slots[model.slots["Medium"][0]][1], 1)
        self.assertEqual(check_queries(model, package, engine)["queries"]["same"]["verdict"], "NO")
