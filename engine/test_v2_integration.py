"""Cross-check the public reporting and binary verification paths."""

import unittest

from author import compile_file
from author_verify import verify_certificate
from molir import parse, pack
from molish import check_queries, check_exit_code
from test_author_properties import EXAMPLES, compile_text


def replay(package, row):
    return verify_certificate(package, bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"]))[1]


class Integration(unittest.TestCase):
    def test_reports_replay_against_their_own_model(self):
        for example, group, name, verdict in (
                ("phase-pump", "queries", "mismatch", "NO"),
                ("phase-pump", "numericProperties", "ratio", "YES"),
                ("modular-dimers", "queries", "odd", "NO"),
                ("modular-dimers", "numericProperties", "parity", "YES"),
                ("population-checkpoint", "queries", "onset", "YES"),
                ("population-checkpoint", "queries", "without_K1", "NO"),
                ("discover-balances", "queries", "overfull", "NO"),
                ("event-response", "properties", "released", "YES"),
                ("event-response", "properties", "blocked", "NO"),
                ("modular-cycle", "refinements", "transfer", "YES")):
            with self.subTest(target=name):
                model, package, engine = compile_file(EXAMPLES / (example + ".mol"))
                report = check_queries(model, package, engine)
                row = report[group][name]
                self.assertEqual(row["verdict"], verdict)
                self.assertEqual(replay(package, row), verdict)
                self.assertEqual(check_exit_code(report), 0)
                if name == "overfull":
                    self.assertEqual(row["derivation"]["premises"], ["discovered_mass_1"])
                if name == "onset":
                    self.assertEqual(len(row["events"]), 13)
                    self.assertEqual(len({tuple(e["binding"]) for e in row["events"][:-1]}), 12)
                    self.assertLessEqual(row["stats"]["states"], 14)

    def test_shared_budget_and_proof_tampering(self):
        for example, name in (("phase-pump", "mismatch"), ("modular-dimers", "odd"),
                              ("population-checkpoint", "without_K1")):
            model, package, engine = compile_file(EXAMPLES / (example + ".mol"))
            row = check_queries(model, package, engine)["queries"][name]
            q = bytes.fromhex(row["queryCbor"])
            raw = parse(bytes.fromhex(row["resultCbor"]), 2)
            proof = raw[-1][0][-1]
            proof.pop()
            with self.assertRaises(ValueError):
                verify_certificate(package, q, pack(2, raw))

    def test_aggregate_guard_dependencies_and_limited_discovery(self):
        args = compile_file(EXAMPLES / "population-checkpoint.mol")
        report = check_queries(*args, discover=["dependencies"])
        deps = report["discovery"]["dependencies"]
        self.assertTrue(any(r["resourceName"] == "Attachment" and r["readerName"] == "begin_anaphase"
                            and r["writerNames"] == ["attach", "detach"] for r in deps))
        limited = check_queries(*args, discover=["dependencies"], max_checks=1)
        self.assertFalse(limited["discovery"]["complete"])
        self.assertEqual(check_exit_code(limited), 3)

    def test_open_relation_also_quantifies_path_properties(self):
        text = (EXAMPLES / "open-recognition.mol").read_text()
        args = compile_text(text + "\nproperty recurrent = infinitely_often occurs signal\n")
        row = check_queries(*args)["properties"]["recurrent"]
        self.assertEqual(replay(args[1], row), row["verdict"])
