"""Symbolic induction, grounded reuse and independent certificate validation."""

import unittest
from unittest.mock import patch

from finite import Engine
from induction import (INDUCTION_QUERY, INDUCTION_RESULT, check_induction, induction_proof,
                       parse_theorem, prove_theorem, specialize, verify_induction)
from molir import dg, pack, parse
from test_author_properties import EXAMPLES, compile_text


SOURCE = (EXAMPLES / "inductive-processing.mol").read_text()
BALANCE = """model Balance
entities Compartment = Pool
counter A of Pool unit molecule max 100
counter B of Pool unit molecule max 100
counter K of Pool unit molecule max 10
counter L of Pool unit molecule max 10
initial A = 50
rule flow when 2 * K >= 2 * L -> decrease A by L & increase B by K
"""


def wire(row):
    return bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])


class SymbolicInduction(unittest.TestCase):
    def test_all_initial_vectors_and_bounds_no_exploration(self):
        model, package, engine = compile_text(SOURCE)
        self.assertEqual(set(model.theorems), {"conserved", "progress", "remaining"})
        with patch.object(Engine, "step", side_effect=AssertionError("no enumeration")):
            for record in model.theorems.values():
                row = prove_theorem(package, engine, record)
                self.assertEqual(row["status"], "PASS")
                self.assertEqual(verify_induction(package, *wire(row)), "YES")
            record = model.theorems["conserved"]
            self.assertEqual([specialize(engine, s, record)[3][1] for s in engine.start], [32, 5005])
            altered, other, larger = compile_text(SOURCE.replace("10000", "1000000").replace("5000", "900000"))
            proof = induction_proof(engine, record)
            check_induction(larger, altered.theorems["conserved"], proof)
            with self.assertRaisesRegex(ValueError, "BINDING"):
                verify_induction(other, *wire(row))

    def test_guarded_monotonicity_and_forged_multipliers(self):
        model, package, engine = compile_text(BALANCE)
        record = parse_theorem(model, "stable", "A + B >= initial(B + A) by induction")
        query, result = wire(prove_theorem(package, engine, record))
        self.assertEqual(verify_induction(package, query, result), "YES")
        proof = parse(result, INDUCTION_RESULT)[-1]
        rid, step = proof[0]
        self.assertEqual(step, [0, 0, 1, 2])
        with patch("induction._find", side_effect=AssertionError("checker may not call the prover")):
            check_induction(engine, record, proof)
        for fake in ([], [[rid, []]], [[rid, [0, 0, 0, 0]]], [[rid, [0, 0, 1, 3]]],
                     [[rid, [0, 1, 1, 2]]], [[rid, [1, 0, 1, 2]]], [[rid + 1, step]], proof * 2):
            forged = pack(INDUCTION_RESULT, [dg(package), dg(query), 0, fake])
            with self.assertRaises(ValueError):
                verify_induction(package, query, forged)
        other = pack(INDUCTION_QUERY, [dg(package), ["stable", 3, record[2]]])
        with self.assertRaisesRegex(ValueError, "BINDING"):
            verify_induction(package, other, result)

    def test_guard_directions_and_incomplete_proof(self):
        for guard, op, status in [("K == L", "==", "PASS"), ("K < L", "<=", "PASS"),
                                  ("K > L", ">=", "PASS"), ("K <= L", ">=", "UNKNOWN"),
                                  ("K != L", "==", "UNKNOWN"), ("K >= 0", "==", "UNKNOWN")]:
            with self.subTest(guard=guard):
                model, package, engine = compile_text(BALANCE.replace("2 * K >= 2 * L", guard))
                record = parse_theorem(model, "bound", f"A + B {op} initial(A + B) by induction")
                row = prove_theorem(package, engine, record)
                self.assertEqual(row["status"], status)
                self.assertEqual(verify_induction(package, *wire(row)), row["verdict"])
                if status == "UNKNOWN":
                    self.assertIsNone(induction_proof(engine, record))
                    query, _ = wire(row)
                    fake = pack(INDUCTION_RESULT, [dg(package), dg(query), 0, []])
                    with self.assertRaisesRegex(ValueError, "COVERAGE"):
                        verify_induction(package, query, fake)

    def test_bad_statement_and_large_initial_sum(self):
        model, package, engine = compile_text(BALANCE)
        for body in ("A == initial(B) by induction", "A == 50 by induction",
                     "A != initial(A) by induction", "1 == initial(1) by induction",
                     "A == initial(A)", "A == initial(X) by induction"):
            with self.assertRaises(ValueError):
                parse_theorem(model, "bad", body)
        record = parse_theorem(model, "large", "4294967295 * A <= initial(4294967295 * A) by induction")
        self.assertEqual(prove_theorem(package, engine, record)["status"], "PASS")
        self.assertIsNone(specialize(engine, engine.start[0], record))
        for bad in (["bad", 1, record[2]], ["bad", 3, ["x", 0, [[99, 1]]]],
                    ["bad", 3, ["molecule", 0, [[1, 1], [1, 1]]]]):
            with self.assertRaisesRegex(ValueError, "INDUCTION"):
                check_induction(engine, bad, [[1, []]])

    def test_strict_guard_and_zero_rule_theorem(self):
        text = BALANCE.replace("2 * K >= 2 * L", "K > L").replace("decrease A by L", "decrease A by L + 1")
        model, package, engine = compile_text(text)
        record = parse_theorem(model, "kept", "A + B >= initial(A + B) by induction")
        self.assertEqual(prove_theorem(package, engine, record)["status"], "PASS")
        _, weaker, weak_engine = compile_text(text.replace("K > L", "K >= L"))
        self.assertEqual(prove_theorem(weaker, weak_engine, record)["status"], "UNKNOWN")
        _, static, unchanged = compile_text(text.split("rule flow")[0])
        self.assertEqual(prove_theorem(static, unchanged, record)["status"], "PASS")
        with self.assertRaisesRegex(ValueError, "INDUCTION_STATEMENT"):
            check_induction(unchanged, ["bogus", 5, ["molecule", 0, [[99, 1]]]], [])

    def test_changing_a_rule_invalidates_semantic_reuse(self):
        model, _, engine = compile_text(SOURCE)
        record = model.theorems["conserved"]
        _, _, changed = compile_text(SOURCE.replace("increase Done by 1", "increase Done by 2"))
        with self.assertRaisesRegex(ValueError, "STEP"):
            check_induction(changed, record, induction_proof(engine, record))
        self.assertIsNone(induction_proof(changed, record))
