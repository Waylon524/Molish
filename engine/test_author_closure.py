"""Explanations of verified closures, including bindings and unreachable members."""

from contextlib import redirect_stdout
from io import StringIO
import unittest

from author import compile_file
from author_closure import closure_conditions
from author_explain import print_explanation
from molish import check_queries
from molish04 import pack, parse, verify_closure
from test_author_properties import EXAMPLES, compile_text


class ClosureConditionTests(unittest.TestCase):
    def test_nuclear_release_under_intervention(self):
        compiled = compile_file(EXAMPLES / "nuclear-cargo-import.mol")
        name = "released_without_GTP"
        plain = check_queries(*compiled)["queries"][name]
        row = check_queries(*compiled, explain=True)["queries"][name]
        self.assertEqual({k: v for k, v in row.items() if k != "closureConditions"}, plain)
        view = row["closureConditions"]
        self.assertTrue(view["complete"])
        self.assertEqual(view["conditions"], ["located(MatureSREBP2, Nucleoplasm)", "none partner(_, MatureSREBP2)"])
        self.assertEqual(view["statesReached"], 3)
        self.assertEqual(view["unit"], "state")
        self.assertEqual([(r["values"], r["count"], r["example"]["step"]) for r in view["patterns"]],
                         [([False, True], 1, 0), ([False, False], 1, 1), ([True, False], 1, 2)])
        output = StringIO()
        with redirect_stdout(output):
            print_explanation(row)
        self.assertIn("true | false", output.getvalue())
        limited = check_queries(*compiled, binding_budget=1, explain=True)["queries"][name]
        self.assertFalse(limited["closureConditions"]["complete"])
        self.assertEqual(limited["resultCbor"], plain["resultCbor"])
        self.assertEqual(limited["closureConditions"]["bindingChecks"], 1)
        self.assertEqual(limited["closureConditions"]["transitionChecks"], 1)
        unknown = check_queries(*compiled, max_checks=1, explain=True)["queries"][name]
        self.assertEqual(unknown["verdict"], "UNKNOWN")
        self.assertNotIn("closureConditions", unknown)

    def test_same_binding_for_plural_conditions_of_source_enum(self):
        source = """model Phases
entities Protein = P, Q, R
state Phase of Protein = empty, first, second
initial is(Phase, Q, first) & is(Phase, R, second)
query phase(p: Protein) = is(Phase, p, empty) & is(Phase, p, first)
"""
        row = check_queries(*compile_text(source), closure_only=True, explain=True)["queries"]["phase"]
        view = row["closureConditions"]
        self.assertEqual(view["unit"], "state-binding")
        self.assertEqual(len(view["conditions"]), 2)
        self.assertEqual([(r["values"], r["example"]["binding"]) for r in view["patterns"]],
                         [([True, False], {"p": "P"}), ([False, True], {"p": "Q"}), ([False, False], {"p": "R"})])
        self.assertEqual([r["count"] for r in view["patterns"]], [1, 1, 1])

    def test_valid_overapproximation_does_not_create_reachable_patterns(self):
        m, package, engine = compile_text("""model Phases
entities Cell = A
state Phase of A = initial, first, second
query conflict = is(Phase, first) & is(Phase, second)
""")
        report = check_queries(m, package, engine, closure_only=True)
        row = report["queries"]["conflict"]
        query = bytes.fromhex(row["queryCbor"])
        outer = parse(bytes.fromhex(row["resultCbor"]), 2)
        inner = parse(outer[2], 2, 3)
        inner[5][0][2].append([[1], [], []])
        outer[2] = pack(2, inner, 3)
        closure = verify_closure(package, query, pack(2, outer), bytes.fromhex(report["caseId"]))
        self.assertEqual(len(closure), 2)
        view = closure_conditions(engine, engine.start[0], closure, [], [], m.query_conditions["conflict"],
                                  [], {}, 10)
        self.assertTrue(view["complete"])
        self.assertEqual(view["statesReached"], 1)
        self.assertEqual([r["values"] for r in view["patterns"]], [[False, False]])
