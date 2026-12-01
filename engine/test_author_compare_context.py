"""Compare already verified case verdicts, including scopes and matched controls."""

import unittest

from author import compile_file
from author_compare import compare_queries, comparison_summary_lines
from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


class CompareContextTests(unittest.TestCase):
    def test_scoped_factorial_and_traceable_matched_controls(self):
        model, package, engine = compile_file(EXAMPLES / "npq-literature" / "synthesis.mol")
        report = check_queries(model, package, engine, all_initials=True)
        states = {i["caseId"]: i["frame"]["states"] for i in report["initialCases"]}
        scope = {cid for cid, state in states.items() if state["VDE"] == "functional"}
        for baseline, restricted, count in (("pool_only", "extra_limit", 1), ("basal", "basal_extra", 0)):
            comparison = compare_queries(model, report, baseline, restricted,
                                         scope="is(VDE, functional)", case_ids=scope)
            summary = comparison["summary"]
            self.assertEqual((summary["total"], summary["excluded"], summary["different"],
                              summary["same"], summary["unknown"]), (16, 1, count, 16 - count, 0))
            self.assertTrue(summary["complete"])
            self.assertIn(f"{count}/16 confirmed different", next(comparison_summary_lines(comparison)))
            self.assertEqual(len(comparison["cases"]), 17)
            if not count:
                self.assertEqual(summary["discriminatingCases"], [])
                continue
            hit, = summary["discriminatingCases"]
            self.assertEqual(hit["context"]["states"], {"Acidification": "permissive", "Pigment": "retained",
                                                       "Ascorbate": "low", "PsbS": "functional", "VDE": "functional"})
            self.assertEqual({c["factor"] for c in hit["controls"]}, {"Acidification", "Pigment", "Ascorbate", "PsbS"})
            for control in hit["controls"]:
                reference = states[control["caseId"]]
                original = states[hit["caseId"]]
                self.assertEqual([k for k in reference if reference[k] != original[k]], [control["factor"]])
                self.assertEqual(reference[control["factor"]], control["value"])
            for item in (hit, *hit["controls"]):
                for name, verdict in zip((baseline, restricted), item["verdicts"]):
                    proof, = [c for c in report["queries"][name]["cases"] if c["caseId"] == item["caseId"]]
                    self.assertEqual(proof["verdict"], verdict)
                    self.assertGreater(proof["usage"]["caseBytes"], 0)

    def test_ground_relation_facts_are_independent_and_counters_can_be_controls(self):
        compiled = compile_text("""model Ligands
entities Ligand = A, B
entities Site = S, T
dynamic holds(Ligand, Site)
counter Dose of S unit level max 1 readonly
state Signal of S = idle, active
initial case default
initial case holds(A, S)
initial case holds(A, S) & holds(B, S)
initial case holds(A, S) & holds(B, S) & Dose = 1
initial case holds(A, T) & holds(B, T)
rule respond when holds(A, S) & holds(B, S) & Dose == 0 -> set(Signal, active)
query base = is(Signal, active)
query off = base without respond
""")
        compared = check_queries(*compiled, all_initials=True, comparisons=[("base", "off")])
        summary = compared["comparisons"][0]["summary"]
        hit, = summary["discriminatingCases"]
        self.assertEqual({(r["kind"], r["factor"], r["value"]) for r in hit["controls"]},
                         {("relations", "holds(B, S)", False), ("counts", "Dose", 1)})
        self.assertEqual(hit["context"]["relations"],
                         {"holds(A, S)": True, "holds(A, T)": False, "holds(B, S)": True, "holds(B, T)": False})

    def test_unknowns_and_missing_scope_never_imply_agreement(self):
        model, package, engine = compile_file(EXAMPLES / "npq-literature" / "synthesis.mol")
        report = check_queries(model, package, engine, all_initials=True, max_initials=1)
        summary = compare_queries(model, report, "pool_only", "extra_limit")["summary"]
        self.assertFalse(summary["complete"])
        self.assertEqual((summary["total"], summary["same"], summary["different"], summary["unknown"]),
                         (17, 1, 0, 16))
        with self.assertRaisesRegex(ValueError, "must match existing initial cases"):
            compare_queries(model, report, "pool_only", "extra_limit", scope="no matches", case_ids=[])


if __name__ == "__main__":
    unittest.main()
