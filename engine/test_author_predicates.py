"""Source-only predicate expansion, safe imports and study reproducibility."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from author import AuthorModel, compile_file
from author_study import run_study
from molish import check_queries
from test_author import EXAMPLES, example, run


class AuthorPredicateTests(unittest.TestCase):
    def test_predicate_compiles_to_same_model_as_primitive_conditions(self):
        model, package, engine = compile_file(EXAMPLES / "predicates.mol")
        self.assertEqual(package, compile_file(EXAMPLES / "receptor-ligand.mol")[1])
        report = check_queries(model, package, engine)
        self.assertEqual(report["queries"]["candidates"]["targetBinding"], {"r": "R1", "l": "L1"})
        self.assertEqual(report["invariants"]["no_wrong_pair"]["status"], "PASS")
        self.assertEqual(report["queries"]["activated"]["events"][0]["binding"], ["R1", "L1"])

    def test_nested_swapped_arguments_enum_hygiene_and_counts(self):
        model, report = run("""model Sample
entities Protein = P1, P2
state Form of Protein = y, x
initial is(Form, P1, x)
predicate labeled(x: Protein) = is(Form, x, x)
predicate pair(x: Protein, y: Protein) = labeled(y) & x != y
predicate ready() = pair(P2, P1)
query result(a: Protein, b: Protein) = pair(b, a)
query count_one = count(p: Protein where labeled(p)) == 1
query yes = ready()
""")
        self.assertEqual(report["queries"]["result"]["targetBinding"], {"a": "P1", "b": "P2"})
        self.assertEqual(report["queries"]["count_one"]["verdict"], "YES")
        self.assertEqual(report["queries"]["yes"]["verdict"], "YES")
        self.assertEqual(len(model.predicates), 3)

    def test_template_arguments_and_unused_formals_are_type_checked(self):
        head = """model Test
entities A = A1
entities B = B1
state Form of A1 = x, y
predicate ready(p: A) = is(Form, x)
template start(t: entity) when ready(t) -> set(Form, y)
"""
        for suffix, diagnostic in (
            ("rule bad = start(B1)", "must belong to A"),
            ("query fail = ready(A1, B1)", "expects 1 arguments"),
            ("predicate loop(x: A) = loop(x)", "recursive predicate"),
            ("predicate unused(p: A) = missing(p)", "unknown condition missing"),
            ("predicate ready(a: A) = is(Form, x)", "duplicate or reserved"),
            ("rule bad when ready(A1) -> ready(A1)", "can only be read"),
        ):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, diagnostic):
                run(head + suffix)

    def test_modules_are_relative_idempotent_and_hashed_from_compiled_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "model.mol"
            path.write_text("model Test\nentities A = A1\nstate Form of A1 = x, y\n"
                            "import library.common\nimport library.wrapper\nquery ok = enabled(A1)\n")
            folder = root / "library"
            folder.mkdir()
            common = folder / "common.mol"
            common.write_text("predicate ready(p: A) = is(Form, x)\n")
            wrapper = folder / "wrapper.mol"
            wrapper.write_text("import library.common\npredicate enabled(q: A) = ready(q)\n")
            manifest = root / "study.json"
            manifest.write_text(json.dumps({"version": 1, "tasks": [{"id": "t", "model": {"path": path.name}}]}))
            task, = run_study(manifest)["tasks"]
            self.assertEqual(task["report"]["queries"]["ok"]["verdict"], "YES")
            self.assertEqual(task["inputs"]["model"]["imports"],
                             {"library/" + f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                              for f in (common, wrapper)})
            with self.assertRaisesRegex(ValueError, "overwrite"):
                run_study(manifest, output=wrapper)
            common.write_text("import library.wrapper\n")
            with self.assertRaisesRegex(ValueError, "import cycle"):
                compile_file(path)
            common.write_text("initial is(Form, y)\n")
            with self.assertRaisesRegex(ValueError, "common.mol:1: modules may contain only"):
                compile_file(path)

    def test_no_path_traversal_or_external_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subdir = root / "model"
            subdir.mkdir()
            outside = root / "outside.mol"
            outside.write_text("predicate ok() = missing(x)\n")
            (subdir / "link.mol").symlink_to(outside)
            for name, diagnostic in (("../outside", "dotted module"), ("link", "under the model directory"),
                                     ("unknown", "cannot import unknown")):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, diagnostic):
                    AuthorModel().read("import " + name, subdir / "model.mol")
