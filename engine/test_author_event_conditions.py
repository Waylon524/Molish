"""Author queries about the prestate and the most recent selected event."""

import unittest

from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


SWITCH = """model Switches
entities Switch = A, B
state Form of Switch = ready, spent
rule fire(p: Switch) when is(Form, p, ready) -> set(Form, p, spent)
rule reset(p: Switch) when is(Form, p, spent) -> set(Form, p, ready)
"""


class AuthorEventConditions(unittest.TestCase):
    def test_filtered_counts_use_the_prestate_and_project_the_same_entity(self):
        source = SWITCH + """
query first(p: Switch) = occurs fire(p) when (is(Form, p, ready) & count(x: Switch where is(Form, x, spent)) == 0) >= 1
query impossible(p: Switch) = occurs fire(p) when (is(Form, p, spent)) >= 1
query twice(p: Switch) = occurs fire(p) when (is(Form, p, ready)) >= 2 & latest(fire(p), reset(p)) == fire(p)
query restricted = twice without reset(A)
"""
        compiled = compile_text(source)
        self.assertEqual(compiled[1], compile_text(SWITCH)[1])
        report = check_queries(*compiled, reachable_bindings=[["restricted", "p"]])
        self.assertEqual(report["queries"]["first"]["verdict"], "YES")
        self.assertEqual(report["queries"]["impossible"]["verdict"], "NO")
        result, = report["reachableBindings"]
        self.assertTrue(result["complete"])
        self.assertEqual([(row["binding"]["p"], row["cases"][0]["verdict"]) for row in result["rows"]],
                         [("A", "NO"), ("B", "YES")])

    def test_latest_preserves_overlapping_matches_and_ignores_other_events(self):
        source = SWITCH + """
query initial_none = latest(fire, fire(A)) == none
query overlap = latest(fire, fire(A)) == fire(A) & latest(fire, fire(A)) == fire & sequence fire(A) then reset(A)
query past_none = latest(fire, fire(A)) == none & occurs fire >= 1
query replaced = latest(fire(A), fire(B)) == fire(A) & sequence fire(A) then fire(B) & occurs fire(A) == 1
query untouched(p: Switch) = latest(fire(p), reset(p)) == none & occurs fire(A) >= 1
"""
        report = check_queries(*compile_text(source), reachable_bindings=[["untouched"]])
        results = report["queries"]
        self.assertEqual(results["initial_none"]["events"], [])
        self.assertEqual(results["initial_none"]["verdict"], "YES")
        self.assertEqual([e["rule"] for e in results["overlap"]["events"]], ["fire", "reset"])
        self.assertEqual(results["past_none"]["verdict"], "NO")
        self.assertEqual(results["replaced"]["verdict"], "NO")
        self.assertEqual([(r["binding"]["p"], r["cases"][0]["verdict"])
                          for r in report["reachableBindings"][0]["rows"]], [("A", "NO"), ("B", "YES")])

    def test_compiled_track_rules_keep_preconditions_bound_to_their_author_operands(self):
        source = (EXAMPLES / "kinesin.mol").read_text() + """
query lifted(h: Head, a: Station) = occurs lift(h, HeadB, a, S1, S2) when (bound(h, a)) >= 1 & latest(lift(h, HeadB, a, S1, S2)) == lift(h, HeadB, a, S1, S2)
"""
        result, = check_queries(*compile_text(source), reachable_bindings=[["lifted", "a"]])["reachableBindings"]
        self.assertTrue(result["complete"])
        yes = [(r["binding"], r["cases"][0]["witnessBinding"]) for r in result["rows"]
               if r["cases"][0]["verdict"] == "YES"]
        self.assertEqual(yes, [({"a": "S0"}, {"h": "HeadA", "a": "S0"})])

    def test_invalid_scopes_and_selectors_are_diagnosed(self):
        for goal in (
            "occurs fire(p) when (is(Form, q, ready)) >= 1",
            "occurs fire(p) when (occurs reset >= 1) >= 1",
            "latest(fire(p), reset(q)) == fire(p)",
            "latest(fire(A), reset(B)) == reset(A)",
            "latest(fire(A), fire(A)) == fire(A)",
        ):
            with self.subTest(goal=goal), self.assertRaises(ValueError):
                compile_text(SWITCH + "query bad(p: Switch, q: Switch) = " + goal + "\n")

    def test_latest_compiles_the_same_set_independently_of_source_order(self):
        compiled = compile_text(SWITCH + """
query chronological = latest(fire(A), reset(A)) == reset(A)
query reversed = latest(reset(A), fire(A)) == reset(A)
query blocked = latest(reset(A), fire(A)) == reset(A) without fire(A)
""")
        report = check_queries(*compiled, comparisons=[("chronological", "blocked")])
        self.assertEqual(compiled[0].queries["chronological"], compiled[0].queries["reversed"])
        self.assertEqual(report["queries"]["chronological"]["queryCbor"], report["queries"]["reversed"]["queryCbor"])
        self.assertEqual(report["comparisons"][0]["cases"][0]["outcome"], "blocked")
