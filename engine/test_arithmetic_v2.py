"""Adversarial tests for phase and modular induction proof records."""

import unittest
from unittest.mock import patch

from arithmetic_v2 import (NUMERIC_QUERY, NUMERIC_RESULT, check_numeric, numeric_case,
                           parse_numeric, prove_numeric, verify_numeric)
from molir import dg, pack, parse
from test_author_properties import compile_text, EXAMPLES


def source(name):
    return (EXAMPLES / (name + ".mol")).read_text()


def artifacts(row):
    return bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])


def explicit(text, **options):
    model, package, engine = compile_text(text)
    record, = model.numeric_properties.values()
    report = prove_numeric(package, engine, record, **options)
    return model, package, engine, report


class PhaseInduction(unittest.TestCase):
    def test_three_hundred_cycle_pump_and_ordinary_case(self):
        model, package, engine, report = explicit(source("phase-pump"))
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["cases"][0]["phaseValues"], [[0, 0], [1, 0], [2, 6], [3, 6]])
        start, = engine.start
        target, _ = model.queries["mismatch"]
        limits = [1, 1, 21, 65536]
        kind, proof, states, checks = numeric_case(engine, start, target, [], limits)
        self.assertEqual((kind, states, checks), (10, 1, 21))
        with patch("arithmetic_v2._infer_phase", side_effect=AssertionError("no discovery during verification")):
            self.assertEqual(verify_numeric(package, *artifacts(report)), "YES")
            self.assertEqual(check_numeric(engine, start, target, [], kind, proof, limits)["checks"], checks)
        self.assertIsNone(numeric_case(engine, start, target, [], [1, 1, 20, 65536]))
        self.assertIsNone(numeric_case(engine, start, target, [], [1, 1, 21, 1]))
        with self.assertRaisesRegex(ValueError, "BUDGET"):
            check_numeric(engine, start, target, [], kind, proof, [1, 1, 20, 65536])
        with self.assertRaises(ValueError):
            check_numeric(engine, start, target, [], kind, [proof[1], proof[0], proof[2]], limits)

    def test_initial_and_transitions_cannot_be_forged(self):
        _, package, _, report = explicit(source("phase-pump"))
        q, r = artifacts(report)
        for edit in ("base", "delta", "missing", "duplicate", "wrong-sign", "short", "verdict"):
            body = parse(r, NUMERIC_RESULT)
            rows = body[3][0][2]
            if edit == "base":
                rows[0][-1] = 1
            elif edit == "delta":
                rows[2][-1] += 1
            elif edit == "missing":
                rows.pop()
            elif edit == "duplicate":
                rows[2] = rows[1]
            elif edit == "wrong-sign":
                rows[1][1] = 1
            elif edit == "short":
                body[3] = []
            else:
                body[2] = 2
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                verify_numeric(package, q, pack(NUMERIC_RESULT, body))
        question = parse(q, NUMERIC_QUERY)
        question[1][2][2] = 2  # opposite phase; even a rebound digest must not help
        query = pack(NUMERIC_QUERY, question)
        body = parse(r, NUMERIC_RESULT)
        body[1] = dg(query)
        with self.assertRaisesRegex(ValueError, "CONCLUSION"):
            verify_numeric(package, query, pack(NUMERIC_RESULT, body))

    def test_mutant_and_incomplete_are_not_accepted(self):
        mutant = source("phase-pump").replace("increase KIn by 2", "increase KIn by 1")
        _, package, _, failed = explicit(mutant)
        self.assertEqual(failed["status"], "FAIL")
        self.assertEqual(len(failed["cases"][0]["events"]), 4)
        q, r = artifacts(failed)
        body = parse(r, NUMERIC_RESULT)
        body[3][0][2].pop()
        with self.assertRaises(ValueError):
            verify_numeric(package, q, pack(NUMERIC_RESULT, body))
        _, _, _, limited = explicit(mutant, max_checks=2)
        self.assertEqual(limited["status"], "UNKNOWN")

    def test_conditional_comparison_signed_offset_and_multiple_starts(self):
        body = """model Phases
entities Tank = P
state Phase of P = a, b
counter X of P unit molecule max 5
counter Y of P unit molecule max 5
initial case Y = 1
initial case Y = 2
rule first when is(Phase, a) -> increase Y by 1 & set(Phase, b)
rule second when is(Phase, b) -> increase X by 1 & set(Phase, a)
theorem lower = when is(Phase, b) then X < Y by induction
"""
        _, p, _, report = explicit(body)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual([row["phaseValues"][1][1] for row in report["cases"]], [-2, -3])
        q, r = artifacts(report)
        forged = parse(r, NUMERIC_RESULT)
        forged[3].reverse()
        with self.assertRaisesRegex(ValueError, "INITIAL"):
            verify_numeric(p, q, pack(NUMERIC_RESULT, forged))
        _, p, _, report = explicit(body, max_initials=1)
        self.assertEqual(verify_numeric(p, *artifacts(report)), "UNKNOWN")


class IntegerArithmetic(unittest.TestCase):
    def test_modulo_and_case_checks(self):
        model, package, engine, report = explicit(source("modular-dimers"))
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["cases"][0]["modulus"], 2)
        self.assertEqual(verify_numeric(package, *artifacts(report)), "YES")
        start, = engine.start
        target, _ = model.queries["odd"]
        limits = [1, 1, 3, 65536]
        proposal = numeric_case(engine, start, target, [], limits)
        self.assertEqual(proposal, (11, [0, 2], 1, 3))
        detail = check_numeric(engine, start, target, [], 11, proposal[1], limits)
        self.assertEqual((detail["initialResidue"], detail["targetResidue"]), (0, 1))
        self.assertIsNone(numeric_case(engine, start, model.queries["even"][0], [], limits))
        for fake in ([0, 3], [0, 0], [0, 1], [9, 2], [], None):
            with self.assertRaises(ValueError):
                check_numeric(engine, start, target, [], 11, fake, limits)
        self.assertIsNone(numeric_case(engine, start, target, [], [1, 1, 2, 65536]))

    def test_weighted_variable_increments_and_multi_initial(self):
        source_text = """model Step
entities Container = P
counter X of P unit molecule max 4096
counter K of P unit molecule max 2
initial K = 1
initial case X = 1
initial case X = 4
rule add when K >= 1 -> increase X by 3 * K
invariant modulo = 2 * X + 1 % 6 == 3 by induction
possible impossible = 2 * X + 1 == 8
"""
        model, package, engine, report = explicit(source_text)
        self.assertEqual(verify_numeric(package, *artifacts(report)), "YES")
        self.assertEqual(len(report["cases"]), 2)
        target, _ = model.queries["impossible"]
        self.assertEqual(numeric_case(engine, engine.start[0], target, [], [2, 4, 4, 300])[1], [0, 6])
        bad = source_text.replace("3 * K", "2 * K")
        _, p, _, report = explicit(bad)
        self.assertEqual(verify_numeric(p, *artifacts(report)), "NO")
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(len(report["cases"][0]["events"]), 1)

    def test_mutant_divisor_binding_and_unsupported(self):
        model, package, _, report = explicit(source("modular-dimers"))
        q, r = artifacts(report)
        body = parse(q, NUMERIC_QUERY)
        body[1][3] = 4
        altered = pack(NUMERIC_QUERY, body)
        result = parse(r, NUMERIC_RESULT)
        result[1] = dg(altered)
        with self.assertRaisesRegex(ValueError, "STEP"):
            verify_numeric(package, altered, pack(NUMERIC_RESULT, result))
        for rhs in ("Mono % 0 == 0", "Mono % 2 == 2", "1 % 2 == 0", "Mono % 2 != 0",
                    "when is(Gate, missing) then Mono == 0 by induction"):
            with self.assertRaises(ValueError):
                parse_numeric(model, "bad", rhs)
