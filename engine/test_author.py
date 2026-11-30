"""Integration tests for the author language, the MolIR verifier and reuse examples."""

import tempfile
import unittest
from pathlib import Path

from author import AuthorModel, compile_file
from molish import check_queries
from molish04 import get_case, pack, parse, verify_closure

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "author"


def example(name):
    return (EXAMPLES / (name + ".mol")).read_text(encoding="utf-8")


def run(source, budget=100_000):
    model = AuthorModel()
    model.read(source, "test.mol")
    package, engine = model.package()
    return model, check_queries(model, package, engine, budget)


class AuthorTests(unittest.TestCase):
    def test_competition_and_material_identity(self):
        _, report = run(example("competitive-inhibition"))
        rows = report["queries"]
        self.assertEqual({k: r["verdict"] for k, r in rows.items()},
                         dict(recovery="YES", competition="NO", locked="NO", no_catalysis="NO"))
        states = rows["recovery"]["frames"]
        self.assertEqual([s["contacts"] for s in states], [
            {"Inhibitor": "ActiveSite"}, {}, {"Substrate": "ActiveSite"}, {"Substrate": "ActiveSite"}, {}])
        self.assertEqual([s["states"]["Form"] for s in states], ["raw", "raw", "raw", "product", "product"])
        free = example("competitive-inhibition").replace("initial bound(Inhibitor, ActiveSite)", "")
        _, alternate = run(free + "\nquery first_inhibitor = bound(Inhibitor, ActiveSite)")
        self.assertEqual(alternate["queries"]["first_inhibitor"]["events"][0]["rule"], "bind_inhibitor")
        self.assertEqual(alternate["queries"]["recovery"]["events"][0]["rule"], "bind_substrate")

    def test_motor_reuse_and_track_extension(self):
        source = example("kinesin")
        model, report = run(source)
        queries = report["queries"]
        self.assertEqual([f["contacts"] for f in queries["two_steps"]["frames"]], [
            {"HeadA": "S0", "HeadB": "S1"}, {"HeadB": "S1"}, {"HeadA": "S2", "HeadB": "S1"},
            {"HeadA": "S2"}, {"HeadA": "S2", "HeadB": "S3"}])
        self.assertEqual([queries[q]["verdict"] for q in ("no_landing", "lost_contact", "backwards")], ["NO"] * 3)
        inherited = total = 0
        for record, origin in model.rules.values():
            _, guards, effects = model.templates[origin]
            inherited += len(guards) + len(effects)
            total += len(record[3]) + len(record[4])
        self.assertEqual((inherited, total), (5, 11))
        extended = source.replace("S0, S1, S2, S3", "S0, S1, S2, S3, S4")
        _, long = run(extended + "\nquery third = bound(HeadA, S4) & bound(HeadB, S3)")
        self.assertEqual([e["rule"] for e in long["queries"]["third"]["events"]], ["lift", "land"] * 3)

    def test_mutant_returns_lost_contact_counterexample(self):
        source = example("kinesin").replace("when bound(support, b) & next(Microtubule, a, b)",
                                            "when next(Microtubule, a, b)")
        _, report = run(source)
        result = report["queries"]["lost_contact"]
        self.assertEqual([e["rule"] for e in result["events"]], ["lift", "lift"])
        self.assertEqual(result["frames"][-1]["contacts"], {})

    def test_budget_and_rejected_proof_edits(self):
        _, partial = run(example("kinesin"), 1)
        for name in ("two_steps", "lost_contact"):
            row = partial["queries"][name]
            self.assertEqual((row["verdict"], row["stop"]), ("UNKNOWN", "check limit"))
        for name in ("no_landing", "backwards"):
            self.assertEqual(partial["queries"][name]["verdict"], "NO")
            self.assertIn("unwrittenCondition", partial["queries"][name])
        _, report = run(example("kinesin"))
        package, case = bytes.fromhex(report["modelCbor"]), bytes.fromhex(report["caseId"])
        for name, verify in (("two_steps", get_case), ("lost_contact", verify_closure)):
            q = report["queries"][name]
            query = bytes.fromhex(q["queryCbor"])
            model_hash, query_hash, inner = parse(bytes.fromhex(q["resultCbor"]), 2)
            body = parse(inner, 2, 3)
            proof = body[5][0][2]
            if name == "two_steps":
                proof[0][0][2] = []
            else:
                proof.pop()
            tampered = pack(2, [model_hash, query_hash, pack(2, body, 3)])
            with self.assertRaises(ValueError):
                verify(package, query, tampered, case)

    def test_diagnostics_and_deterministic_cbor(self):
        source = example("competitive-inhibition")
        for invalid, message in (
                ("initial bound(Substrate, ActiveSite)", "occupancy conflict"),
                ("rule bad = bind(ActiveSite, Substrate)", "expected actor"),
                ("rule bad = release(Substrate)", "expected 2 arguments"),
                ("rule bad = missing(Substrate)", "unknown template"),
                ("query bad = is(Form, blue)", "unknown value"),
                ("query bad = vacant(ActiveSite) without missing", "unknown intervention")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, r"test.mol:\d+: .*" + message):
                run(source + "\n" + invalid)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.mol"
            path.write_text(source + "\n# unchanged semantics\n", encoding="utf-8")
            self.assertEqual(compile_file(path)[1], compile_file(EXAMPLES / "competitive-inhibition.mol")[1])
