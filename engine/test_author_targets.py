"""Witness bindings, entity identity and budget-equivalent static matching."""

import unittest
from itertools import product
from unittest.mock import patch

from molish import check_queries
from molish04 import make_result, parse, replay_witness
from solver03 import RuleBindings
from test_author_properties import EXAMPLES, compile_text


class AuthorTargetTests(unittest.TestCase):
    def test_named_witnesses_and_certified_counterexample(self):
        receptor = (EXAMPLES / "receptor-ligand.mol").read_text()
        model, package, engine = compile_text(receptor)
        report = check_queries(model, package, engine)
        shared = report["queries"]["shared_ligand"]
        self.assertEqual((shared["events"], shared["targetBinding"]), ([], {"l": "L2"}))
        query = bytes.fromhex(shared["queryCbor"])
        initial, = engine.start
        for invalid in ([], [model.entities["R1"][0]], [model.entities["L1"][0]]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "GOAL"):
                replay_witness(package, query, make_result(package, query, initial, [], invalid),
                               bytes.fromhex(report["caseId"]))

        source = (EXAMPLES / "complex-subunit.mol").read_text()
        model, package, engine = compile_text(source)
        mechanism = "\n".join(line for line in source.splitlines()
                              if not line.startswith(("query ", "invariant ", "expect ")))
        self.assertEqual(compile_text(mechanism)[1], package)
        report = check_queries(model, package, engine)
        rows = report["queries"]
        self.assertEqual(rows["shared_subunit"]["targetBinding"], {"a": "C1", "b": "C2", "s": "Shared"})
        self.assertEqual(rows["affected_member"]["targetBinding"], {"c": "C1", "s": "Alpha"})
        self.assertEqual([e["rule"] for e in rows["affected_member"]["events"]], ["flag"])
        self.assertEqual(rows["without_flag"]["closureSize"], 1)
        self.assertNotIn("targetBinding", rows["without_flag"])
        self.assertEqual(report["invariants"]["at_most_one_affected"]["status"], "PASS")
        changed = check_queries(*compile_text(source + "\nfact has_part(C2, Alpha)"))
        inv = changed["invariants"]["at_most_one_affected"]
        self.assertEqual(inv["status"], "FAIL")
        self.assertEqual(inv["violation"]["targetBinding"], {"a": "C1", "b": "C2"})
        self.assertEqual([e["binding"] for e in inv["violation"]["events"]], [["C1", "Alpha"], ["C2", "Alpha"]])
        exhausted = check_queries(model, package, engine, max_checks=1)["queries"]["affected_member"]
        self.assertEqual(exhausted["verdict"], "UNKNOWN")
        self.assertNotIn("targetBinding", exhausted)

    def test_sparse_rule_and_query_against_cartesian_search(self):
        def group(prefix):
            return ", ".join(f"{prefix}{i}" for i in range(1, 33))
        source = f"""model Sparse
entities Receptor = {group('R')}
entities Ligand = {group('L')}
static recognizes(Receptor, Ligand)
fact recognizes(R32, L32)
state Signal of R32 = off, on
rule signal(r: Receptor, l: Ligand) when recognizes(r, l) & is(Signal, off) -> set(Signal, on)
query signaled = is(Signal, on)
query pair(r: Receptor, l: Ligand) = recognizes(r, l)
query blocked(r: Receptor, l: Ligand) = recognizes(r, l) & is(Signal, on) without signal"""
        compiled = compile_text(source)
        for limit in (1, 1023, 1024, 1025, 1026, 4096):
            fast = check_queries(*compiled, max_checks=limit)["queries"]
            with patch.object(RuleBindings, "candidates", lambda p, state: enumerate(product(*p.domains))):
                reference = check_queries(*compiled, max_checks=limit)["queries"]
            for name, row in fast.items():
                ref = reference[name]
                self.assertEqual((row["queryCbor"], row["resultCbor"], row["stats"]["checks"]),
                                 (ref["queryCbor"], ref["resultCbor"], ref["stats"]["checks"]))
        self.assertEqual(fast["signaled"]["stats"]["checks"], 1026)
        self.assertEqual(reference["signaled"]["stats"]["ruleBindingsTested"], 1024)
        self.assertEqual(fast["signaled"]["stats"]["ruleBindingsTested"], 1)
        self.assertEqual(reference["pair"]["stats"]["targetBindingsTested"], 1024)
        self.assertEqual(fast["pair"]["stats"]["targetBindingsTested"], 1)
        self.assertEqual(fast["pair"]["targetBinding"], {"r": "R32", "l": "L32"})
        self.assertEqual(fast["blocked"]["closureSize"], 1)

    def test_types_and_identity(self):
        identity = "model Identity\nentities Node = A, B"
        both = compile_text(identity + "\nquery pair(a: Node, b: Node) = a != b")
        self.assertEqual(both[1], compile_text(identity)[1])
        self.assertEqual(check_queries(*both)["queries"]["pair"]["targetBinding"], {"a": "A", "b": "B"})
        source = """model Nodes
entities Node = A, B
static edge(Node, Node)
fact edge(A, A) & edge(A, B)
state Mark of Node = off, on
template label(x: entity, y: entity) when x != y & edge(x, y) -> set(Mark, y, on)
rule mark(p: Node, q: Node) = label(p, q)
query other(n: Node) = n!=A & is(Mark, n, on)
query self_loop(n: Node) = edge(n, n)
query alias(p: Node, q: Node) = edge(p, p) & edge(q, q) & p != q
query same = A != A
"""
        rows = check_queries(*compile_text(source))["queries"]
        self.assertEqual(rows["other"]["targetBinding"], {"n": "B"})
        self.assertEqual(rows["other"]["events"][0]["binding"], ["A", "B"])
        self.assertEqual(rows["self_loop"]["targetBinding"], {"n": "A"})
        self.assertEqual(rows["alias"]["verdict"], "NO")
        self.assertEqual(rows["same"]["verdict"], "NO")
        for line, error in [
                ("query bad(p: Missing) = A != p", "unknown group"),
                ("query bad(p: Node, p: Node) = p != B", "duplicate parameter"),
                ("invariant bad(A: Node) = not (edge(A, A))", "shadows declaration"),
                ("query bad(p: Node) = p != x", "unknown entity or parameter"),
                ("query bad = Mark != A", "unknown entity or parameter"),
                ("rule bad when edge(A, A) -> A != B", "inequality is a condition"),
                ("entities Other = C\nquery bad(p: Other) = edge(p, p)", "must belong to Node")]:
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, error):
                compile_text(source + line)

    def test_projection_preserves_fine_witness_and_specialized_inequality(self):
        source = """model Contacts
use occupancy
actors Head = A, B
sites Site = Left, Right
track T = Left, Right
initial bound(A, Left) & bound(B, Right)
static selected(Head, Site)
fact selected(B, Right)
rule lift(h: Head, s: Site, t: Site) = release(h, s) when next(T, s, t) & s != t
query choose(h: Head, s: Site, t: Site) = bound(h, s) & s != t & selected(h, s)
query lifted(s: Site) = vacant(s)"""
        rows = check_queries(*compile_text(source), contact_views=["choose"])["queries"]
        fine = rows["choose"]
        view = fine["projection"]
        self.assertEqual(fine["targetBinding"], {"h": "B", "s": "Right", "t": "Left"})
        self.assertEqual(view["targetBinding"], fine["targetBinding"])
        self.assertEqual(view["goal"], {"retained": ["bound(h, s)", "s != t"], "omitted": ["selected(h, s)"]})
        result = parse(parse(bytes.fromhex(view["resultCbor"]), 2)[2], 2, 3)
        self.assertEqual(result[5][0][2][1], [2, 4, 3])
        self.assertEqual(rows["lifted"]["events"][0]["binding"], ["A", "Left", "Right"])
