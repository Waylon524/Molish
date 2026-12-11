"""Source declarations and CLI options produce the same replayable artifacts."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from molish import check_queries, check_exit_code
from test_author_properties import EXAMPLES, compile_text


class ProofCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "sample.mol"
        self.report = self.root / "proofs.json"

    def run_cli(self, *args, code=0):
        proc = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("molish.py")), *map(str, args)],
                              capture_output=True, text=True, cwd=self.root)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stdout + proc.stderr

    def test_directives_flags_reproduction_and_af_semantics(self):
        self.source.write_text((EXAMPLES / "path-properties.mol").read_text() + """
inevitable unconditional = transported
#dependencies unconditional
#assumptions if_no_closing
""")
        flags = ["--dependencies", "transported", "--evidence", "if_no_closing"]
        out = self.run_cli("check", self.source, *flags, "-o", self.report)
        self.assertIn("must-reach unconditional: NO", out)
        self.assertIn("must-reach if_no_closing: YES", out)
        self.assertIn("trace: open_gate -> transit", out)
        doc = json.loads(self.report.read_bytes())
        self.assertNotIn("unconditional", doc["queries"])
        self.assertEqual(doc["inevitable"]["unconditional"]["verdict"], "NO")
        self.assertEqual(doc["dependencies"]["unconditional"]["cases"][0]["proof"]["kind"], "cycle")
        self.assertEqual(doc["dependencyViews"]["if_no_closing"], ["assumptions", "evidence"])
        self.run_cli("verify", self.report, "--source", self.source, "--check-options", *flags)
        self.run_cli("check", self.source, "--dependencies", "missing", code=2)

    def test_module_hash_and_overwrite_protection(self):
        shutil.copy(EXAMPLES / "predicates.mol", self.source)
        module = self.root / "molecular" / "binding.mol"
        module.parent.mkdir()
        shutil.copy(EXAMPLES / "molecular" / "binding.mol", module)
        self.run_cli("check", self.source, "-o", self.report)
        doc = json.loads(self.report.read_bytes())
        self.assertIn("molecular/binding.mol", doc["provenance"]["sha256"]["imports"])
        self.run_cli("verify", self.report, "--source", self.source)
        self.run_cli("compile", self.source, "-o", module, code=2)
        self.run_cli("check", self.source, "-o", module, code=2)
        module.write_text(module.read_text() + "\n# Elaborates identically, but inputs changed.\n")
        self.assertIn("SHA-256", self.run_cli("verify", self.report, "--source", self.source, code=2))

    def test_assertions_and_undischarged_proofs(self):
        base = (EXAMPLES / "dimerization.mol").read_text()
        group = check_queries(*compile_text(base + "\nalways both = Mono + 2 * Dimer == 32 & Dimer == 0"))
        self.assertEqual(group["invariants"]["both"]["status"], "FAIL")
        self.assertEqual(group["invariants"]["both"]["decisivePart"], "both.2")
        self.assertEqual(check_exit_code(group), 1)
        failed = check_queries(*compile_text(base + "\ntheorem growth = Dimer >= initial(Dimer) by induction"))
        self.assertEqual(failed["theorems"]["growth"]["status"], "UNKNOWN")
        self.assertEqual(check_exit_code(failed), 3)
        limited = check_queries(*compile_text(base + "\ntheorem total = Mono + 2 * Dimer == initial(Mono + 2 * Dimer) by induction"),
                                max_checks=1)
        self.assertEqual(limited["theorems"]["total"]["stop"], "check limit")
