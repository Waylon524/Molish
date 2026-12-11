"""End-to-end reuse, case scoping and rejection of forged proof edges."""

import unittest
from unittest.mock import patch

from author_verify import verify_certificate
from molir import parse, pack, dg
from molish import check_queries, check_exit_code
from test_author_properties import compile_text, EXAMPLES

TRANSFER = (EXAMPLES / "transfer-proofs.mol").read_text()
BASE = TRANSFER.split("invariant")[0]
CONSERVATION = "invariant conserved = NA + NB + NC + ND == 32\n"


def artifacts(outcome):
    return [bytes.fromhex(outcome[key]) for key in ("queryCbor", "resultCbor")]


class Composition(unittest.TestCase):
    def test_reuse_explicit_and_automatic_without_search_in_checker(self):
        for source, names in [(TRANSFER, ["conserved", "upper_bound"]),
                              (BASE + CONSERVATION + "query split33 = NB >= 17 & ND >= 16", ["conserved"])]:
            compiled = compile_text(source)
            report = check_queries(*compiled)
            row = report["queries"]["split33"]
            self.assertEqual((row["verdict"], row["stats"]["states"]), ("NO", 1))
            self.assertEqual(row["derivation"]["premises"], names)
            self.assertEqual(row["derivation"]["targetConditions"], ["NB >= 17", "ND >= 16"])
            with patch("proof_context.find_combinations", side_effect=AssertionError("no search")):
                self.assertEqual(verify_certificate(compiled[1], *artifacts(row))[1], "NO")
            if "split32" in report["queries"]:
                positive = report["queries"]["split32"]
                self.assertEqual(verify_certificate(compiled[1], *artifacts(positive))[1], "YES")
                self.assertEqual(len(positive["events"]), 62)

    def test_chained_lemmas_equality_and_multiple_premises(self):
        source = """model Store
entities Compartments = P
counter A of P unit molecule max 100
counter B of P unit molecule max 100
counter C of P unit molecule max 100
counter D of P unit molecule max 100
initial A = 30 & C = 20
rule r when A >= 1 -> decrease A by 1 & increase B by 1
rule s when C >= 1 -> decrease C by 1 & increase D by 1
invariant left = A + B == 30
invariant right = C + D == 20
lemma together = A + B + C + D == 50 by linear using right, left
lemma bd = B + D <= 50 by linear using together
query excess = B + D > 50 without r
"""
        compiled = compile_text(source)
        report = check_queries(*compiled)
        self.assertEqual(check_exit_code(report), 0)
        row = report["invariants"]["bd"]["violation"]
        self.assertEqual(row["derivation"]["premises"], ["left", "right", "together"])
        self.assertEqual(verify_certificate(compiled[1], *artifacts(row))[1], "NO")
        self.assertEqual(report["queries"]["excess"]["verdict"], "NO")

    def test_symbolic_specialization_and_distinct_initials(self):
        text = BASE + """
initial case NA = 31
initial case NA = 32
theorem total = NA + NB + NC + ND == initial(NA + NB + NC + ND) by induction
query each split = NB >= 17 & ND >= 15
"""
        compiled = compile_text(text)
        report = check_queries(*compiled, all_initials=True)
        theorem = report["theorems"]["total"]
        self.assertEqual(verify_certificate(compiled[1], *artifacts(theorem)), ("induction theorem", "YES"))
        row = report["queries"]["split"]
        self.assertEqual([case["verdict"] for case in row["cases"]], ["NO", "YES"])
        self.assertEqual(verify_certificate(compiled[1], *artifacts(row))[1], "NO")
        query, result = artifacts(row)
        forged = parse(result, 2)
        forged[5][1][1:] = forged[5][0][1:]
        with self.assertRaisesRegex(ValueError, "CONTRADICTION"):
            verify_certificate(compiled[1], query, pack(2, forged))

    def test_tampered_nodes_edges_weights_and_budgets(self):
        compiled = compile_text(TRANSFER)
        query, result = artifacts(check_queries(*compiled)["queries"]["split33"])
        for edit in ("weight", "direction", "forward", "unused", "false", "empty", "wrong-rule"):
            body = parse(result, 2)
            nodes, rows = body[5][0][2]
            if edit == "weight":
                rows[0][0][3] = 0
            elif edit == "direction":
                rows[0][0][2] = 1
            elif edit == "forward":
                nodes[1][2][0][0][1] = 1
            elif edit == "unused":
                nodes.append(nodes[0])
            elif edit == "false":
                nodes[0][1][3][1] = 31
            elif edit == "wrong-rule":
                nodes[0][1][2][2][0][1] = 2
            else:
                rows.clear()
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                verify_certificate(compiled[1], query, pack(2, body))
        question = parse(query, 1)
        question[4][2] = 1
        limited = pack(1, question)
        body = parse(result, 2)
        body[1] = dg(limited)
        with self.assertRaisesRegex(ValueError, "shared check budget"):
            verify_certificate(compiled[1], limited, pack(2, body))

    def test_shared_budget_checked_before_expanding_a_mixed_closure(self):
        text = BASE + """
initial case NA = 31
initial case NA = 32
theorem total = NA + NB + NC + ND == initial(NA + NB + NC + ND) by induction
query split = NB >= 17 & ND >= 15
"""
        compiled = compile_text(text)
        row = check_queries(*compiled, all_initials=True)["queries"]["split"]
        query, result = artifacts(row)
        body = parse(result, 2)
        body[5].reverse()
        first = body[5][0]
        first[1:] = [1, [first[0]]]
        question = parse(query, 1)
        question[4][2] = 1
        limited = pack(1, question)
        body[1] = dg(limited)
        with patch("finite.Engine.edges", side_effect=AssertionError("expanded over budget")):
            with self.assertRaisesRegex(ValueError, "shared check budget"):
                verify_certificate(compiled[1], limited, pack(2, body))

    def test_unproved_properties_are_never_assumptions(self):
        leak = BASE + "rule leak when NA == 32 -> increase NB by 1\n" + CONSERVATION + """
query more = NA + NB + NC + ND > 32
"""
        report = check_queries(*compile_text(leak))
        self.assertEqual(report["invariants"]["conserved"]["status"], "FAIL")
        self.assertEqual(report["queries"]["more"]["verdict"], "YES")
        partial = check_queries(*compile_text(TRANSFER), max_checks=2)
        self.assertEqual(partial["invariants"]["conserved"]["status"], "UNKNOWN")
        self.assertNotIn("derivation", partial["queries"]["split33"])
        slow = check_queries(*compile_text(TRANSFER), closure_only=True)
        self.assertEqual(slow["queries"]["split33"]["verdict"], "UNKNOWN")

    def test_closure_as_premise(self):
        source = """model Limited
entities Group = P
counter X of P unit molecule max 90
counter Y of P unit molecule max 90
rule fill when X < 2 -> increase X by 1
always limited = X <= 2
lemma doubled = 2 * X <= 4 by linear using limited
query excessive = X >= 3
"""
        compiled = compile_text(source)
        report = check_queries(*compiled)
        item = report["invariants"]["doubled"]["violation"]
        self.assertEqual([step["kind"] for step in item["derivation"]["steps"]], ["closure", "contradiction"])
        self.assertEqual(verify_certificate(compiled[1], *artifacts(item))[1], "NO")
        query, result = artifacts(item)
        body = parse(result, 2)
        body[5][0][2][0][0][2].pop()
        with self.assertRaisesRegex(ValueError, "CLOSURE"):
            verify_certificate(compiled[1], query, pack(2, body))
