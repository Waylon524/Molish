"""Citations on one verified witness retain their scopes, identities and stances."""

import unittest

from author import compile_file
from author_withdrawal_trace import witness_withdrawal, witness_withdrawal_lines
from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


class WithdrawalTraceTests(unittest.TestCase):
    def test_temporal_witness_distinguishes_independent_evidence_assumptions_and_opposition(self):
        model = compile_text("""model Mechanism
entities Protein = A
static ready(Protein)
fact ready(A)
state Activity of A = off, on
rule activate when ready(A) & is(Activity, off) -> set(Activity, on)
rule alternative when is(Activity, off) -> set(Activity, on)
source Paper1 = literature "issuer" "one" "1" "urn:paper:1"
source Paper2 = literature "issuer" "two" "1" "urn:paper:2"
source Notes = human "group" "notes" "1" "urn:notes"
claim Paper1 observation supports rule activate
claim Paper2 literature supports rule activate
claim Paper1 literature supports fact ready(A)
claim Paper2 literature opposes fact ready(A)
claim Notes assumption supports fact ready(A)
query ordered = occurs activate >= 1 & ready(A)
""")
        report = check_queries(*model, explain=True)
        result = witness_withdrawal(report, "ordered", ["Paper1"])
        self.assertEqual((result["formalVerdict"], result["auditedWitnesses"], result["affectedWitnesses"]),
                         ("YES", 1, 1))
        case, = result["cases"]
        event, pre, goal = case["premises"]
        self.assertEqual((event["rule"], event["step"], event["after"]["sources"]), ("activate", 1, ["Paper2"]))
        self.assertEqual([p["location"] for p in (pre, goal)], ["precondition", "goal"])
        for premise in (pre, goal):
            self.assertEqual(premise["after"], {"basis": "assumption", "sources": [], "assumptions": ["Notes"]})
        self.assertEqual(case["history"][0]["matchingSteps"], [1])
        both = witness_withdrawal(report, "ordered", ["Paper1", "Notes"])
        self.assertEqual(both["cases"][0]["premises"][-1]["after"]["basis"], "missing")
        self.assertIn("Notes [assumption]", "\n".join(witness_withdrawal_lines(result)))
        with self.assertRaisesRegex(ValueError, "requires explanations"):
            witness_withdrawal(check_queries(*model), "ordered", ["Paper1"])

    def test_psbs_withdrawal_changes_one_verified_witness_and_preserves_the_model_verdict(self):
        model = compile_file(EXAMPLES / "npq-literature" / "psbs.mol")
        report = check_queries(*model, explain=True, all_initials=True)
        audit = witness_withdrawal(report, "appreciable_qE", ["Johnson2011"])
        hit, = [c for c in audit["cases"] if c.get("affected")]
        self.assertEqual(audit["affectedWitnesses"], 1)
        self.assertEqual(audit["formalVerdict"], report["queries"]["appreciable_qE"]["verdict"])
        self.assertEqual(audit["auditedWitnesses"] + audit["noPositiveWitness"] + audit["unknown"], 11)
        self.assertEqual(hit["formalVerdict"], "YES")
        rule, = hit["premises"]
        self.assertEqual((rule["rule"], rule["before"]["sources"], rule["after"]["basis"]),
                         ("gradient_rescue", ["Johnson2011"], "missing"))
        self.assertEqual(audit["unknown"], 0)
        limited = check_queries(*model, explain=True, all_initials=True, max_initials=1)
        audit = witness_withdrawal(limited, "appreciable_qE", ["Johnson2011"])
        self.assertEqual((audit["noPositiveWitness"], audit["unknown"], audit["auditedWitnesses"]), (1, 10, 0))


if __name__ == "__main__":
    unittest.main()
