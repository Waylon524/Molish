"""Typed static facts in author models, query proofs and contact views."""

import unittest

from author_symbols import read_symbols
from molish import check_queries
from molir import parse
from test_author_properties import EXAMPLES, compile_text


class StaticRelationTests(unittest.TestCase):
    def test_named_export_adds_only_the_requested_table(self):
        fixtures = [
            ("hydrogen-bonds", "hbond", [["A_Ser42_OG", "B_Asp87_OD1"], ["A_Tyr55_OH", "B_Glu91_OE2"]]),
            ("complex-subunit", "has_part", [["C1", "Alpha"], ["C1", "Shared"], ["C2", "Beta"], ["C2", "Shared"]]),
        ]
        for fixture, relation, rows in fixtures:
            with self.subTest(fixture=fixture):
                compiled = compile_text((EXAMPLES / (fixture + ".mol")).read_text())
                plain = check_queries(*compiled)
                exported = check_queries(*compiled, static_relations=[relation])
                self.assertEqual(exported.pop("staticRelations"), {relation: rows})
                self.assertEqual(exported, plain)

    def test_named_export_without_a_query(self):
        source = """model Tuples
entities Member = Z, A
static triple(Member, Member, Member)
static empty(Member)
dynamic mutable(Member)
fact triple(A, Z, A) & triple(Z, A, A) & triple(A, Z, A)
"""
        compiled = compile_text(source)
        result = check_queries(*compiled, static_relations=["triple", "empty", "triple"])
        self.assertEqual(result["staticRelations"], {"empty": [], "triple": [["Z", "A", "A"], ["A", "Z", "A"]]})
        self.assertNotIn("triple", check_queries(*compiled, static_relations=["empty"])["staticRelations"])
        for name in ("mutable", "missing", "bound"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "declared static relation"):
                check_queries(*compiled, static_relations=[name])

    def test_both_examples_and_one_fact_interventions(self):
        cases = [
            ("receptor-ligand", "shared_ligand", "unlisted_pair", "r1_active", "r2_active",
             "activate", ["R1", "L1"], "recognizes(R2, L1)", ["R2", "L1"]),
            ("complex-subunit", "shared_subunit", "unlisted_part", "c1_affected", "c2_affected",
             "flag", ["C1", "Alpha"], "has_part(C2, Alpha)", ["C2", "Alpha"]),
        ]
        for file, shared, absent, enabled, blocked, rule, binding, pair, new_binding in cases:
            with self.subTest(file=file):
                source = (EXAMPLES / (file + ".mol")).read_text()
                model, package, engine = compile_text(source)
                report = check_queries(model, package, engine)
                queries = report["queries"]
                self.assertTrue(all(x["status"] == "PASS" for x in report["expectations"].values()))
                self.assertEqual(queries[shared]["events"], [])
                self.assertEqual(queries[absent]["unwrittenCondition"]["condition"], pair)
                event, = queries[enabled]["events"]
                self.assertEqual((event["rule"], event["binding"]), (rule, binding))
                self.assertEqual(queries[blocked]["closureSize"], 2)

                # Change just the pair table; both the direct answer and rule applicability change.
                changed = check_queries(*compile_text(source + "\nfact " + pair))
                self.assertEqual(changed["symbolsDigest"], report["symbolsDigest"])
                self.assertNotEqual(changed["modelDigest"], report["modelDigest"])
                self.assertEqual(changed["queries"][absent]["verdict"], "YES")
                new_event, = changed["queries"][blocked]["events"]
                self.assertEqual((new_event["rule"], new_event["binding"]), (rule, new_binding))

    def test_static_only_is_directed_and_canonical(self):
        base = "model Order\nentities Node = A, B, C\nstatic precedes(Node, Node)\n"
        facts = "fact precedes(A, B) & precedes(B, C)\n"
        queries = """query forward = precedes(A, B)
query reverse = precedes(B, A)
query indirect = precedes(A, C)
invariant acyclic_pair = not (precedes(A, B) & precedes(B, A))"""
        model, package, engine = compile_text(base + facts + queries)
        self.assertEqual(package, compile_text(base + "fact precedes(B, C)\nfact precedes(A, B)\n" + facts)[1])
        report = check_queries(model, package, engine)
        self.assertEqual(report["queries"]["forward"]["verdict"], "YES")
        self.assertEqual(report["queries"]["forward"]["events"], [])
        for name, pair in (("reverse", "B, A"), ("indirect", "A, C")):
            self.assertEqual(report["queries"][name]["unwrittenCondition"]["condition"], f"precedes({pair})")
        self.assertEqual(report["invariants"]["acyclic_pair"]["status"], "PASS")
        core = parse(package, 0)[0]
        self.assertEqual(core[2], [[2, [3, 3], 0, []]])
        self.assertEqual(core[6], [[2, [1, 2]], [2, [2, 3]]])
        self.assertEqual(core[7][1], [[[], [], []]])
        self.assertEqual(read_symbols(package)[1]["relations"], [[2, "precedes", [3, 3]]])
        renamed = compile_text((base + facts).replace("precedes", "follows"))[1]
        self.assertEqual(core, parse(renamed, 0)[0])
        self.assertNotEqual(read_symbols(package)[0], read_symbols(renamed)[0])
        legacy = check_queries(*compile_text(base + queries), closure_only=True)
        self.assertEqual(legacy["queries"]["forward"]["closureSize"], 1)

    def test_complete_tuples_in_rules_queries_and_claims(self):
        source = (EXAMPLES / "cofactor-compatibility.mol").read_text()
        rows = check_queries(*compile_text(source), binding_targets=["combinations", "unlisted"])["queries"]
        found = rows["combinations"]["bindingsAtEnd"]
        self.assertTrue(found["complete"])
        self.assertEqual(found["matches"], [{"e": "E1", "s": "S1", "c": "C1"},
                                           {"e": "E1", "s": "S2", "c": "C2"},
                                           {"e": "E2", "s": "S1", "c": "C2"}])
        self.assertEqual(rows["unlisted"]["verdict"], "NO")
        self.assertNotIn("bindingsAtEnd", rows["unlisted"])
        extended = source + """
static intact(Enzyme)
fact intact(E1)
state Form of Substrate = raw, processed
rule process(e: Enzyme, s: Substrate, c: Cofactor) when intact(e) & fits(e,s,c) -> set(Form,s,processed)
source Notes = human "test" "illustrative combinations" "1" "urn:test"
claim Notes assumption supports fact fits(E1,S1,C1)
query processed = is(Form,S1,processed)
invariant declared = not (intact(E1) & not fits(E1,S1,C1))
"""
        report = check_queries(*compile_text(extended), explain=True)
        event, = report["queries"]["processed"]["events"]
        self.assertEqual(event["binding"], ["E1", "S1", "C1"])
        conditions = {g["test"]: g for g in event["explanation"]["conditions"]}
        self.assertIn("intact(E1)", conditions)
        self.assertEqual(conditions["fits(E1, S1, C1)"]["factClaims"][0]["source"], "Notes")
        self.assertEqual(report["invariants"]["declared"]["status"], "PASS")
        for invalid in ["fact fits(E1,S1)", "fact fits(E1,S1,S2)", "fact intact(S1)",
                        "rule bad when intact(E1) -> add intact(E2)"]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                compile_text(extended + invalid)

    def test_types_arity_and_read_only(self):
        base = """model Typed
entities Complex = C
entities Subunit = S
static part(Complex, Subunit)
state Tag of C = off, on
template tag(c: entity, s: entity) when part(c, s) -> set(Tag, on)
"""
        for source, error in [
            ("static empty()", "expected comma-separated names"),
            ("static keyed(Complex) key(1)", "does not accept keys"),
            ("static unknown(Complex, Missing)", "unknown group Missing"),
            ("static is(Complex, Complex)", "reserved predicate"),
            ("entities part = X", "duplicate or reserved"),
            ("fact other(C, S)", "declared static relation"),
            ("fact part(C, C)", "C must belong to Subunit"),
            ("fact part(C, x)", "unknown entity or parameter x"),
            ("query bad = part(S, C)", "S must belong to Complex"),
            ("query bad = part(C, S, S)", "expects two arguments"),
            ("rule bad(s: Subunit) when part(s, S) -> set(Tag, on)", "s must belong to Complex"),
            ("rule bad(c: Complex) = tag(c, c)", "c must belong to Subunit"),
            ("rule bad when is(Tag, off) -> part(C, S)", "static relation part is read-only"),
        ]:
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, error):
                compile_text(base + source)
        source = base + "fact part(C, S)\nrule mark(c: Complex, s: Subunit) = tag(c, s)\nquery goal = is(Tag, on)"
        event, = check_queries(*compile_text(source))["queries"]["goal"]["events"]
        self.assertEqual(event["binding"], ["C", "S"])

    def test_contact_view_omits_static_facts(self):
        source = """model Contact
use occupancy
actors Protein = P
sites Pocket = S
static fits(Protein, Pocket)
fact fits(P, S)
rule attach(p: Protein, s: Pocket) = bind(p, s) when fits(p, s)
query goal = fits(P, S) & bound(P, S)"""
        report = check_queries(*compile_text(source), contact_views=["goal"])
        view = report["queries"]["goal"]["projection"]
        self.assertEqual(view["goal"], {"retained": ["bound(P, S)"], "omitted": ["fits(P, S)"]})
        self.assertEqual(view["events"][0]["binding"], ["P", "S"])
        coarse = bytes.fromhex(view["modelCbor"])
        self.assertEqual(parse(coarse, 0)[0][6], [])
        self.assertEqual(read_symbols(coarse)[1]["relations"], [])
