import unittest
from unittest.mock import patch

from author_verify import verify_certificate
from molir import pack, parse
from molish import check_queries, check_exit_code
from test_author_properties import EXAMPLES, compile_text

SOURCE = (EXAMPLES / "open-recognition.mol").read_text()


class OpenWorld(unittest.TestCase):
    def test_explicit_and_implicit_unknowns_and_sensitivity(self):
        m, package, e = compile_text(SOURCE)
        report = check_queries(m, package, e)
        self.assertEqual(check_exit_code(report), 0)
        self.assertEqual(report["openWorld"]["unknownFacts"], ["recognizes(R1, L2)", "recognizes(R2, L2)"])
        self.assertEqual(report["queries"]["known"]["verdict"], "YES")
        self.assertEqual(report["queries"]["blocked"]["verdict"], "NO")
        row = report["queries"]["sensitive"]
        self.assertEqual((row["verdict"], row["someWorlds"], row["allWorlds"]), ("CONTINGENT", "YES", "NO"))
        self.assertEqual([s["changedPairs"] for s in row["sensitivity"]], [2, 0])
        q, r = [bytes.fromhex(row[k]) for k in ("queryCbor", "resultCbor")]
        with patch("molish.bounded", side_effect=AssertionError("no search")):
            self.assertEqual(verify_certificate(package, q, r)[1], "CONTINGENT")
        for tamper in ("omit", "duplicate", "verdict"):
            b = parse(r, 25)
            if tamper == "omit":
                b[3].pop()
            elif tamper == "duplicate":
                b[3][1] = b[3][0]
            else:
                b[2] = 1
            with self.assertRaises(ValueError):
                verify_certificate(package, q, pack(25, b))

    def test_incomplete_coverage_cannot_certify_universal(self):
        report = check_queries(*compile_text(SOURCE), max_worlds=1)
        row = report["queries"]["known"]
        self.assertEqual((row["verdict"], row["someWorlds"], row["allWorlds"]), ("UNKNOWN", "YES", "UNKNOWN"))
        self.assertEqual(check_exit_code(report), 3)
        self.assertEqual(report["queries"]["sensitive"]["verdict"], "UNKNOWN")
        self.assertEqual(check_queries(*compile_text(SOURCE), max_checks=1)["queries"]["sensitive"]["verdict"], "UNKNOWN")

    def test_denials_are_typed_and_consistent(self):
        for line in ("deny recognizes(R1, L1)", "fact recognizes(R2, L2)", "unknown recognizes(L1, R1)"):
            with self.assertRaises(ValueError):
                compile_text(SOURCE + line)
        with self.assertRaisesRegex(ValueError, "open static"):
            compile_text(SOURCE.replace("open static", "static"))

    def test_interpret_negation_per_world(self):
        report = check_queries(*compile_text(SOURCE + "possible absent = not recognizes(R2, L2)\n"))
        negative = report["queries"]["absent"]["worldVerdicts"]
        self.assertEqual(negative, ["YES", "YES", "NO", "NO"])
        self.assertTrue(all(a != b for a, b in zip(negative, report["queries"]["sensitive"]["worldVerdicts"])))
