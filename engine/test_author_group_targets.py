"""Author-level target references and finite group expansion reuse ordinary MolIR guards."""

import unittest

from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


class AuthorGroupTargets(unittest.TestCase):
    def test_referenced_target_inherits_binding_names_and_initial_quantifier(self):
        source = """model Transport
entities Cargo = A, B
state Location of Cargo = outside, inside
initial case default
initial case is(Location, B, inside)
rule enter(c: Cargo) when is(Location, c, outside) -> set(Location, c, inside)
query each internal(c: Cargo) = is(Location, c, inside)
query restricted = internal without enter(A)
"""
        long = source.replace("restricted = internal", "each restricted(c: Cargo) = is(Location, c, inside)")
        options = {"comparisons": [("internal", "restricted")], "binding_targets": ["restricted"]}
        report = check_queries(*compile_text(source), **options)
        self.assertEqual(check_queries(*compile_text(long), **options), report)
        restricted = report["queries"]["restricted"]
        self.assertEqual(restricted["verdict"], "YES")
        self.assertEqual([case["targetBinding"] for case in restricted["cases"]], [{"c": "B"}] * 2)
        for line, error in (
                ("query missing = absent without enter", "unknown query target"),
                ("query chain = restricted without enter", "baseline query"),
                ("query bad(x: Cargo) = internal without enter", "inherits its target parameters"),
                ("query any bad = internal without enter", "inherits its initial quantifier")):
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, error):
                compile_text(source + line)

    def test_all_in_rules_queries_and_templates_keeps_member_evidence(self):
        source = """model Assembly
entities Subunit = A, B
entities Complex = C
state Form of Subunit = raw, ready, spent
state Stage of C = waiting, complete
template finish(x: entity) when all is(Form, Subunit, ready) -> set(Stage, complete) & set(Form, x, spent)
rule finish_both = finish(A) when all is(Form, Subunit, ready)
rule prepare(s: Subunit) when is(Form, s, raw) -> set(Form, s, ready)
query fresh = all is(Form, Subunit, raw)
query ready = all is(Form, Subunit, ready)
query blocked = ready without prepare(B)
"""
        expanded = source
        for value in ("raw", "ready"):
            expanded = expanded.replace(f"all is(Form, Subunit, {value})",
                                        f"is(Form, A, {value}) & is(Form, B, {value})")
        compiled = compile_text(source)
        report = check_queries(*compiled, explain=True)
        self.assertEqual(report, check_queries(*compile_text(expanded), explain=True))
        self.assertEqual(report["queries"]["fresh"]["events"], [])
        self.assertEqual(report["queries"]["blocked"]["verdict"], "NO")
        self.assertEqual([text for _, text in compiled[0].query_conditions["blocked"]],
                         ["is(Form, A, ready)", "is(Form, B, ready)"])
        for body, error in (
                ("all is(Form, Complex, ready)", "expects group Subunit"),
                ("all is(Stage, Complex, ready)", "expects a per-member state"),
                ("all is(Form, Subunit, missing)", "unknown value missing"),
                ("all other(Form, Subunit, ready)", "expected all is")):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, error):
                compile_text(source + "query invalid = " + body)

    def test_32_members_expand_identically_with_a_ground_dependency(self):
        source = (EXAMPLES / "kinetochore-checkpoint.mol").read_text()
        members = [f"K{i}" for i in range(1, 33)]
        source = source.replace("entities Kinetochore = K1, K2", "entities Kinetochore = " + ", ".join(members))
        attached = [f"is(Attachment, {member}, attached)" for member in members]
        source += "\ninitial " + " & ".join(attached[:-1]) + "\nquery blocked_last = onset without attach(K32)"
        expanded = source.replace("all is(Attachment, Kinetochore, attached)", " & ".join(attached))
        model, package, engine = compile_text(source)
        self.assertEqual(compile_text(expanded)[1], package)
        report = check_queries(model, package, engine)
        onset = report["queries"]["onset"]
        self.assertEqual([event["rule"] for event in onset["events"]], ["attach", "begin_anaphase"])
        self.assertEqual(onset["events"][0]["binding"], ["K32"])
        blocked = report["queries"]["blocked_last"]
        self.assertEqual(blocked["verdict"], "NO")
        self.assertIn("unreachableChain", blocked)
