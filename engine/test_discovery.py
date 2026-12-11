"""Candidate mining must preserve exact units, coefficients, bounds and trust separation."""

import unittest

from arithmetic_v2 import discover, prove_numeric
from induction import prove_theorem
from test_author_properties import compile_text, EXAMPLES


class Discovery(unittest.TestCase):
    def test_integer_basis_and_recheck(self):
        _, package, engine = compile_text((EXAMPLES / "discover-balances.mol").read_text())
        result = discover(engine, ["conservation", "invariants", "dependencies"])
        self.assertTrue(result["complete"])
        self.assertEqual([r[2][2] for r in result["records"]], [[[1, 1], [2, 2]]])
        self.assertEqual(result["properties"][0][3:], [2, 0])
        for record in result["records"]:
            self.assertEqual(prove_theorem(package, engine, record)["status"], "PASS")
        for record in result["properties"]:
            self.assertEqual(prove_numeric(package, engine, record)["status"], "PASS")
        self.assertEqual(len(result["dependencies"]), 2)
        for item in result["dependencies"]:
            self.assertEqual(item["potentialWriters"], sorted(engine.rules))
        limit = discover(engine, ["conservation"], max_checks=1)
        self.assertFalse(limit["complete"])
        self.assertLessEqual(limit["checks"], 1)

    def test_multiple_units_and_no_fake_rates(self):
        _, _, engine = compile_text((EXAMPLES / "sodium-potassium-pump.mol").read_text())
        result = discover(engine, "conservation")
        self.assertEqual(len(result["records"]), 3)
        self.assertEqual(sorted(r[2][0] for r in result["records"]), ["adenylate", "ion", "ion"])
        text = """model Vary
entities Container = P
counter X of P unit molecule max 10
counter Y of P unit molecule max 10
counter Z of P unit molecule max 10
initial X = 5 & Z = 1
rule act when X >= 1 -> decrease X by Z & increase Y by 1
rule energy when Z < 5 -> increase Z by 1
"""
        _, _, e = compile_text(text)
        self.assertEqual(discover(e, "conservation")["records"], [])
        _, _, e = compile_text(text.replace("increase Y by 1", "increase Y by Z"))
        self.assertEqual(discover(e, "conservation")["records"][0][2][2], [[1, 1], [2, 1]])

    def test_mixed_initials_do_not_publish_a_shared_residue(self):
        src = (EXAMPLES / "dimerization.mol").read_text()
        src += "\ninitial case Mono = 1\ninitial case Mono = 2\n"
        _, _, e = compile_text(src)
        self.assertEqual(discover(e, "invariants")["properties"], [])
