import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from author import AuthorModel, compile_file
from molir import dg, pack, parse
from refinement import check_refinement, verify_refinement

ROOT = Path(__file__).resolve().parents[1] / "examples" / "author"
SAMPLE = ROOT / "modular-cycle.mol"
SOURCE = SAMPLE.read_text()


def run(source, **options):
    model = AuthorModel()
    model.read(source, SAMPLE)
    package, _ = model.package()
    row = check_refinement(package, model.refinements["transfer"], **options)
    return package, row, bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])


class Refinement(unittest.TestCase):
    def test_all_steps_and_both_sides_have_checked_closures(self):
        package, result, query, proof = run(SOURCE)
        self.assertEqual((result["status"], result["fineStates"], result["coarseStates"]), ("PASS", 13, 5))
        with patch("refinement._search", side_effect=AssertionError("must not solve again")):
            self.assertEqual(verify_refinement(package, query, proof), "YES")
        model, _, _ = compile_file(SAMPLE)
        self.assertEqual(set(model.import_digests), {"coarse/cycle.mol", "mechanisms/convert.mol"})
        for index in (0, 1):
            with self.subTest(table=index):
                body = parse(proof, 22)
                body[3][index].pop(1)
                with self.assertRaisesRegex(ValueError, "closure"):
                    verify_refinement(package, query, pack(22, body))
        body = parse(proof, 22)
        body[3][1][0].append([])
        with self.assertRaisesRegex(ValueError, "malformed"):
            verify_refinement(package, query, pack(22, body))

    def test_failed_simulation_is_a_replayable_path_not_just_lack_of_proof(self):
        for source, detail in ((SOURCE.replace("Raw=Fresh + process__Held", "Raw=Fresh"), "edge"),
                               (SOURCE.replace("Raw=Fresh + process__Held", "Raw=Done + process__Held"), "initial"),
                               (SOURCE.replace("Batch=1", "Batch=2"), "edge")):
            with self.subTest(failure=detail):
                package, item, query, result = run(source)
                self.assertEqual((item["verdict"], verify_refinement(package, query, result)), ("NO", "NO"))
                record = parse(result, 22)
                self.assertEqual(record[3][0], detail)
                record[3][0] = "coarse"
                with self.assertRaises(ValueError):
                    verify_refinement(package, query, pack(22, record))

    def test_tampered_projection_and_insufficient_budget(self):
        package, _, query, proof = run(SOURCE)
        modified = parse(query, 21)
        modified[1][5][0][1][0] = "ion"
        with self.assertRaisesRegex(ValueError, "unit"):
            verify_refinement(package, pack(21, modified), proof)
        modified = parse(query, 21)
        modified[2][2] = 1
        limited = pack(21, modified)
        with self.assertRaisesRegex(ValueError, "binding"):
            verify_refinement(package, limited, proof)
        body = parse(proof, 22)
        body[1] = dg(limited)
        with patch("finite.Engine.edges", side_effect=AssertionError("must first check budget")):
            with self.assertRaisesRegex(ValueError, "check limit"):
                verify_refinement(package, limited, pack(22, body))
        for config in (dict(max_checks=1), dict(max_initials=1)):
            source = SOURCE if "max_checks" in config else SOURCE.replace(
                "initial Fresh = 4", "initial case Fresh = 4\ninitial case Fresh = 3 & Done = 1")
            package, item, query, result = run(source, **config)
            self.assertEqual(item["status"], "UNKNOWN")
            self.assertEqual(verify_refinement(package, query, result), "UNKNOWN")

    def test_no_unmapped_fields_or_wrong_units(self):
        for a, b in (("Raw=Fresh + process__Held, ", ""), ("Raw=", "Extra=Fresh, Raw="),
                     ("Raw=", "Raw=Fresh, Raw="), ("Raw=Fresh + process__Held", "Raw=4"),
                     ("coarse.cycle", "../escape"), ("preserves conserved", "preserves missing")):
            with self.subTest(a=a,b=b), self.assertRaises(ValueError):
                run(SOURCE.replace(a,b))

    def test_slot_projection_coarse_violation_and_refinement_recursion(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "fine.mol"
            coarse = src.with_name("abstract.mol")
            mechanism = ("model Gate\nentities System = Cell\nstate Phase of Cell = resting, active\n"
                         "rule activate when is(Phase, resting) -> set(Phase, active)\n")
            src.write_text(mechanism + "refine check = abstract preserves safe via Phase=Phase\n")
            coarse.write_text(mechanism + "never safe = is(Phase, active)\n")
            model, package, _ = compile_file(src)
            row = check_refinement(package, model.refinements["check"])
            self.assertEqual((row["status"], row["reason"]), ("FAIL", "coarse property violated"))
            coarse.write_text(mechanism + "never safe = is(Phase, resting) & is(Phase, active)\n")
            model, package, _ = compile_file(src)
            self.assertEqual(check_refinement(package, model.refinements["check"])["status"], "PASS")
            coarse.write_text(coarse.read_text().replace("resting, active", "active, resting"))
            with self.assertRaisesRegex(ValueError, "ordered fine labels"):
                compile_file(src)
            coarse.write_text(src.read_text())
            with self.assertRaisesRegex(ValueError, "nested refinement"):
                compile_file(src)
