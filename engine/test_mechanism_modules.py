import tempfile
import unittest
from pathlib import Path

from author import AuthorModel
from author_verify import verify_certificate
from mechanism_modules import module_reports
from molish import check_queries

ROOT = Path(__file__).resolve().parents[1] / "examples" / "author"
SAMPLE = ROOT / "modular-cycle.mol"
SOURCE = SAMPLE.read_text().split("refine transfer")[0]


def run(source):
    model = AuthorModel()
    model.read(source, SAMPLE)
    package, engine = model.package()
    report = check_queries(model, package, engine)
    if "modules" not in report:
        report.update(module_reports(model, package, engine, report, max_checks=100000, max_initials=None))
    return model, package, report


class Modules(unittest.TestCase):
    def test_local_names_shared_ports_and_contract(self):
        model, package, report = run(SOURCE)
        self.assertEqual(set(model.import_digests), {"mechanisms/convert.mol"})
        self.assertEqual(report["queries"]["completed"]["verdict"], "YES")
        self.assertEqual(len(report["queries"]["completed"]["events"]), 8)
        for alias in ("process", "recover"):
            item = report["modules"][alias]
            self.assertEqual(item["parameters"], {"Batch": 1})
            self.assertEqual(item["ports"]["Gate"], "Gate")
            self.assertIn(alias + "__Held", model.counters)
            self.assertIn(alias + "__Phase", model.slots)
            check = item["guarantees"][alias + "__protected"]
            self.assertEqual(check["composed"], "PASS")
            isolated = check["isolated"]
            self.assertEqual(isolated["status"], "PASS")
            self.assertEqual(verify_certificate(package, bytes.fromhex(isolated["queryCbor"]),
                                                bytes.fromhex(isolated["resultCbor"]))[1], "NO")
        _, _, batch = run(SOURCE.replace("Batch=1", "Batch=2"))
        self.assertEqual(len(batch["queries"]["completed"]["events"]), 4)

    def test_interference_invalidates_local_guarantee(self):
        _, _, report = run(SOURCE + "rule break_lock when is(Gate, busy) -> set(Gate, idle)\n")
        check = report["modules"]["process"]["guarantees"]["process__protected"]
        self.assertEqual((check["isolated"]["status"], check["composed"]), ("PASS", "FAIL"))
        self.assertEqual(check["interferingTrace"], ["process__take", "break_lock"])

    def test_mismatched_interfaces_and_unit_safety(self):
        for a, b, error in (("Dst=Done", "Dst=Fresh", "alias"), ("Batch=1", "Other=1", "missing parameter"),
                            ("Batch=1", "Batch=1, Foo=Done", "unknown ports"),
                            ("idle, busy", "busy, idle", "ordered values"),
                            ("Fresh of Pool unit molecule", "Fresh of Pool unit ion", "molecule counter"),
                            ("Fresh of Pool unit molecule max 4", "Fresh of Pool unit molecule max 4 readonly",
                             "writable molecule"), ("mechanisms.convert", "../other", "dotted module")):
            with self.subTest(a=a, b=b), self.assertRaisesRegex(ValueError, error):
                run(SOURCE.replace(a, b, 1))

    def test_scope_does_not_capture_host_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = SOURCE.split("use mechanisms")[0] + "use other as probe(Src=Fresh)\n"
            for guard, effect, reason in (("Done >= 1", "decrease Src by 1", "unknown counter"),
                                          ("Src >= 1", "decrease Src by 1", "read-only counter")):
                (root / "other.mol").write_text("module Test\nport counter Src unit molecule readonly\n"
                                                 f"rule bad when {guard} -> {effect}\n")
                with self.assertRaisesRegex(ValueError, reason):
                    AuthorModel().read(source, root / "test.mol")
