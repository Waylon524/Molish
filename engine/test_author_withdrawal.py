"""Source sensitivity keeps checked evidence matches distinct from formal reachability."""

import unittest

from author import compile_file
from author_withdrawal import withdraw_source
from molish import check_queries
from molish04 import replay_witness, result_case, verify_closure, verify_unwritten
from test_author_properties import EXAMPLES, compile_text


CORPUS = """
model Example
entities Specimen = A, B
state Assay of A readonly = dark, lit
counter N of A unit sample max 2 readonly
initial case default
initial case is(Assay, lit) & N = 1
static signal(Specimen)
static background(Specimen)
fact signal(A) & signal(B) & background(A) & background(B)
source Paper = literature "Journal" "PMID 12345" "1" "urn:trial"
source Database = database "Database" "entry 1" "1" "https://pubmed.ncbi.nlm.nih.gov/12345/"
source Supplement = literature "Journal" "different locator" "1" "urn:trial-supplement"
source Independent = literature "Journal" "another study" "1" "urn:other"
source Theory = human "Author" "assumption" "1" "urn:theory"
claim Paper observation supports fact signal(A)
claim Database literature supports fact signal(A)
claim Supplement literature supports fact signal(A)
claim Independent observation mentions fact signal(A)
claim Independent literature opposes fact signal(A)
claim Independent observation supports fact signal(B) when is(Assay, lit)
claim Theory assumption supports fact background(B)
query any_signal(s: Specimen) = signal(s) & background(s)
query dark_row = signal(A)
query negated = not signal(A)
query each in_light = is(Assay, lit) & N >= 1 & signal(B)
"""


def analyze(compiled, source, query, **options):
    report = check_queries(*compiled)
    return withdraw_source(*compiled, report, source, query, **options)


class SourceWithdrawalTests(unittest.TestCase):
    def test_npq_cross_paper_join_and_independent_proofs(self):
        compiled = compile_file(EXAMPLES / "npq-literature" / "light-history.mol")
        report = check_queries(*compiled)
        query = "different_history_responses"
        study = withdraw_source(*compiled, report, "Kappel2025", query)
        self.assertEqual((study["formalVerdict"], study["before"], study["after"]), ("YES", "match", "no-match"))
        case, = study["cases"]
        facts = {p["fact"]: p["after"] for p in case["before"]["premises"]}
        self.assertEqual(facts["observed(AcuteLowProbe, VDEdef, FasterTransient)"]["sources"], ["Kalituho2007"])
        self.assertEqual(facts["observed(GrowthHistory, VDEdef, NoGrowthShift)"]["basis"], "missing")
        for side in ("before", "after"):
            view = study["views"][case[side]["view"]]
            blobs = [bytes.fromhex(view[k]) for k in ("modelCbor", "queryCbor", "resultCbor")]
            cid = bytes.fromhex(case["caseId"])
            _, _, (_, kind, _) = result_case(*blobs, cid)
            if side == "before":
                self.assertEqual(kind, 0)
                replay_witness(*blobs, cid)
            else:
                self.assertIn(kind, (1, 2))
                (verify_closure if kind == 1 else verify_unwritten)(*blobs, cid)
        self.assertEqual(compiled[0].package()[0], compiled[1])
        self.assertEqual(report["queries"][query], check_queries(*compiled)["queries"][query])

    def test_grouped_sources_alternative_binding_scopes_and_assumptions(self):
        study = analyze(compile_text(CORPUS), "Paper", "any_signal", source_groups=[["Database", "Supplement"]])
        self.assertEqual(study["withdrawnSources"], ["Database", "Paper", "Supplement"])
        self.assertTrue(study["complete"])
        dark, lit = study["cases"]
        for case in (dark, lit):
            self.assertEqual(case["before"]["binding"], {"s": "A"})
            self.assertEqual(case["before"]["witnessBasis"], "includes-assumptions")
            premises = {p["fact"]: p for p in case["before"]["premises"]}
            self.assertEqual(premises["signal(A)"]["after"]["basis"], "missing")
            self.assertEqual(premises["signal(A)"]["before"]["sources"], study["withdrawnSources"])
            self.assertEqual(premises["background(A)"]["after"]["basis"], "author-declared")
        self.assertEqual(dark["after"]["status"], "no-match")
        self.assertEqual(lit["after"]["binding"], {"s": "B"})
        self.assertEqual(lit["after"]["witnessBasis"], "includes-assumptions")
        supports = {p["fact"]: p["after"] for p in lit["after"]["premises"]}
        self.assertEqual(supports["background(B)"]["assumptions"], ["Theory"])
        self.assertEqual(supports["signal(B)"]["sources"], ["Independent"])
        retained = analyze(compile_text(CORPUS), "Paper", "dark_row")
        self.assertEqual(retained["cases"][0]["after"]["premises"][0]["after"]["sources"], ["Supplement"])

    def test_partial_coverage_never_proves_missing_or_exhaustive(self):
        compiled = compile_text(CORPUS)
        exhausted = analyze(compiled, "Independent", "in_light", budget=1)
        self.assertEqual((exhausted["status"], exhausted["before"], exhausted["after"]),
                         ("partial", "undetermined", "undetermined"))
        limited = analyze(compiled, "Independent", "in_light", max_initials=1)
        self.assertFalse(limited["complete"])
        self.assertEqual(limited["after"], "no-match")  # "each" already fails for dark.
        self.assertEqual(limited["cases"][1]["after"]["status"], "undetermined")
        with self.assertRaisesRegex(ValueError, "unknown withdrawal source"):
            analyze(compiled, "absent", "in_light")
        with self.assertRaisesRegex(ValueError, "sourceGroups"):
            analyze(compiled, "Paper", "in_light", source_groups=[["Paper", "absent"]])

    def test_scope_boundaries_and_corpus_controls(self):
        self.assertEqual(analyze(compile_text(CORPUS), "Paper", "negated")["status"], "unsupported-target")
        scope = analyze(compile_file(EXAMPLES / "npq-literature" / "light-history.mol"), "Kappel2025", "wt_history")
        self.assertEqual((scope["status"], scope["formalVerdict"]), ("unsupported-target", "YES"))
        study = analyze(compile_file(EXAMPLES / "npq-literature" / "pigments.mol"), "P18", "same_NPQ_sign_two_contexts")
        self.assertEqual(study["after"], "no-match")
        facts = study["cases"][0]["before"]["premises"]
        self.assertEqual(sum(p["after"]["basis"] == "missing" for p in facts), 3)
        self.assertEqual(sum(p["after"]["sources"] == ["M02"] for p in facts), 3)


if __name__ == "__main__":
    unittest.main()
