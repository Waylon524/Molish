"""Compatibility and polarity of direct state properties, names and AF declarations."""

import unittest

from author import AuthorModel
from test_author import example, run
from test_author_properties import compile_text


class AuthorConstructTests(unittest.TestCase):
    def test_direct_invariant_is_byte_equivalent_to_forbidden_violation(self):
        old = example("dimerization")
        direct = old.replace("not (Mono + 2 * Dimer != 32)", "Mono + 2 * Dimer == 32")
        self.assertEqual(run(old)[1], run(direct)[1])
        for operator, negation in (("==", "!="), ("!=", "=="), ("<=", ">"), (">", "<="),
                                   ("<", ">="), (">=", "<")):
            with self.subTest(operator=operator):
                m, _, _ = compile_text(old + f"\nalways x = Mono {operator} 20\nnever y = Mono {negation} 20\n")
                self.assertEqual(m.invariants["x"], m.invariants["y"])
                self.assertEqual(m.query_conditions["x"], m.query_conditions["y"])

    def test_per_type_state_default_fixed_enums_and_member_count(self):
        source = """model Sample
entities Protein = P1, P2
state Phase of P1 = empty, first, second
state State of Protein = off, half, full
initial is(Phase, second) & is(State, P1, full)
always basal(p: Protein) = is(State, p, off)
always inactive = is(Phase, empty)
always positive = count(p: Protein where is(State, p, full)) >= 1
never bad = is(Phase, first) & is(State, P2, half)
"""
        model, _, engine = compile_text(source)
        self.assertEqual(model.invariant_parts, {"basal": ["basal", "basal.2"],
                                                 "inactive": ["inactive", "inactive.2"]})
        for label in ("basal", "inactive"):
            statuses = []
            for name in model.invariant_parts[label]:
                binders, conditions = model.invariants[name]
                statuses.append(any(engine.guards(engine.start[0], conditions, b) for b in engine.domain_bindings(binders)))
            self.assertEqual(statuses, [False, True])
        self.assertFalse(engine.guards(engine.start[0], model.invariants["positive"][1], ()))
        self.assertFalse(engine.guards(engine.start[0], model.invariants["bad"][1], ()))

    def test_compound_typed_predicate_and_missing_key_values(self):
        source = """model Assembly
entities Protein = A, B
entities Complex = C
dynamic part(Protein, Complex) key(1)
initial part(A, C)
state Form of Protein = off, on
predicate free(p: Protein) = none part(p, _) & is(Form, p, off)
always unbound(p: Protein) = free(p)
"""
        model, _, engine = compile_text(source)
        self.assertEqual(model.invariant_parts["unbound"], ["unbound", "unbound.2"])
        self.assertEqual(model.target_parameters["unbound.2"], ["p", "witness.2"])
        self.assertTrue(engine.guards(engine.start[0], model.invariants["unbound.2"][1], (1, 3)))

    def test_declarations_aliases_and_explicit_premises(self):
        source = example("compartment-transfer") + """
theorem mass = NA + NB + NC + ND == initial(NA + NB + NC + ND)
    by induction
lemma upper_bound = NB + ND <= 32
    by linear using conserved, mass
possible hit = NB >= 17
each possible hits = hit
#dependencies hit
#assumptions upper_bound
#evidence mass  # a request with a trailing comment
"""
        model, _, _ = compile_text(source)
        self.assertEqual(model.lemma_premises, {"upper_bound": ("conserved", "mass")})
        self.assertEqual(model.directives, [("dependencies", "hit"), ("assumptions", "upper_bound"), ("evidence", "mass")])
        self.assertEqual(model.query_quantifiers, {"hit": 0, "hits": 1})
        self.assertEqual(model.queries["hit"], model.queries["hits"])
        self.assertEqual(model.invariants["upper_bound"][1][0][:2], [7, 4])
        model, _, _ = compile_text(example("path-properties"))
        self.assertEqual(model.inevitable, ["if_no_closing"])
        self.assertEqual(model.queries["if_no_closing"][1], ["close"])

    def test_diagnostics_include_source_and_safe_guidance(self):
        invalid = [
            ("#dependencies absent", "unknown dependency"),
            ("lemma invalid = 1 == 1 by linear using missing", "unknown or forward premise"),
            ("lemma invalid = 1 == 1 by linear using premature", "single linear premise"),
            ("inevitable bad = occurs transit >= 1", "current-state goal"),
            ("expect reachable if_no_closing", "possible query"),
            ("always impossible = I != I", "use never"),
            ("possible broken =\n    invalid(I)", "unknown condition"),
        ]
        source = example("path-properties")
        for extra, error in invalid:
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, rf"sample.mol:{len(source.splitlines())+1}: .*{error}"):
                AuthorModel().read(source + extra, "sample.mol")
