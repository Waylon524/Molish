import json
import tempfile
import unittest
from pathlib import Path

from author import compile_file
from author_verify import verify_certificate
from molish import check_queries
from proof_session import dialogue
from test_author_properties import EXAMPLES, compile_text

TOTAL = "invariant conserved = NA + NB + NC + ND == 32"
BOUND = "lemma bound = NB + ND <= 32 by linear using conserved"


class Dialogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.args = compile_file(EXAMPLES / "proof-dialogue.mol")
        cls.goal = dialogue(*cls.args, "split33")
        cls.template = cls.goal["proposalTemplate"]

    def test_goal_and_successful_chain(self):
        self.assertEqual(self.goal["status"], "UNKNOWN")
        self.assertEqual(self.goal["openObligations"][0]["stop"], "state limit")
        proposal = dict(self.template, declarations=[TOTAL, BOUND])
        result = dialogue(*self.args, "split33", proposal)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["status"], "NO")
        self.assertEqual(result["usedPremises"], ["conserved", "bound"])
        row = result["answer"]
        self.assertEqual(verify_certificate(self.args[1], *(bytes.fromhex(row[f]) for f in
                         ("queryCbor", "resultCbor")))[1], "NO")
        self.assertFalse(self.args[0].invariants)
        self.assertEqual(check_queries(*self.args)["obligations"]["split33"]["proposalTemplate"], self.template)

    def test_unproved_or_false_submissions_do_not_leak(self):
        for line, verdict in (("invariant falsehood = NB >= 1", "FAIL"),
                              ("theorem unsupported = NA == initial(NA) by induction", "UNKNOWN")):
            proposal = dict(self.template, declarations=[TOTAL, line])
            result = dialogue(*self.args, "split33", proposal)
            self.assertFalse(result["accepted"])
            self.assertEqual(result["submissions"][line.split()[1]]["status"], verdict)
            self.assertEqual(result["knownFacts"], [])
            self.assertEqual(result["status"], "UNKNOWN")

    def test_bound_to_goal_and_no_rule_injection(self):
        for key in ("protocol", "target", "queryDigest", "modelDigest", "extra"):
            with self.assertRaises(ValueError):
                dialogue(*self.args, "split33", dict(self.template, declarations=[TOTAL], **{key: "changed"}))
        for line in ("rule free -> increase NB by 1", "import private", TOTAL + "\ninitial NB = 1",
                     "assume total", "possible split33 = NB == 1"):
            with self.assertRaises(ValueError):
                dialogue(*self.args, "split33", dict(self.template, declarations=[line]))

    def test_open_world_and_failed_induction_explain_their_own_obligations(self):
        open_goal = dialogue(*compile_file(EXAMPLES / "open-recognition.mol"), "sensitive")
        self.assertNotIn("proposalTemplate", open_goal)
        self.assertEqual(open_goal["status"], "CONTINGENT")
        self.assertEqual([r["fact"] for r in open_goal["openObligations"]], ["recognizes(R2, L2)"])
        text = (EXAMPLES / "proof-dialogue.mol").read_text() + "theorem local = NA == initial(NA) by induction\n"
        pending = dialogue(*compile_text(text), "local")["openObligations"]
        self.assertEqual({r["rule"] for r in pending}, {"moveA", "moveD"})

    def test_cli_exchange_and_proposal_protection(self):
        import subprocess
        import sys
        cli = EXAMPLES.parents[1] / "bin" / "molish"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "proposal.json"
            data = json.dumps(dict(self.template, declarations=[TOTAL]))
            path.write_text(data)
            args = [sys.executable, "-B", str(cli), "assist", str(EXAMPLES / "proof-dialogue.mol"),
                    "split33", "--proposal", str(path)]
            accepted = subprocess.run(args, capture_output=True, check=True)
            self.assertEqual(json.loads(accepted.stdout)["status"], "NO")
            self.assertEqual(subprocess.run([*args, "-o", str(path)], capture_output=True).returncode, 2)
            self.assertEqual(path.read_text(), data)
