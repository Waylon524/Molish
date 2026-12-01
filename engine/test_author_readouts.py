"""External observations describe experimental contrasts independently of reachability."""

import json
import tempfile
import unittest
from pathlib import Path

from author import compile_file
from author_readouts import load_readouts, withdrawn_readouts
from molish import check_queries
from test_author_properties import EXAMPLES


PANEL = EXAMPLES / "npq-literature" / "psbs.mol"
READOUTS = PANEL.with_suffix(".readouts.json")


class ExperimentalReadouts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.package, cls.engine = compile_file(PANEL)
        cls.doc = json.loads(READOUTS.read_text(encoding="utf-8"))

    def load(self, doc, model=None, engine=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "readouts.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            return load_readouts(path, model or self.model, engine or self.engine)

    def test_real_results_reference_and_model_identity(self):
        baseline = check_queries(self.model, self.package, self.engine, all_initials=True)
        sidecar = load_readouts(READOUTS, self.model, self.engine)
        high, double_mutant, restored = sidecar["readouts"]
        self.assertEqual(high["values"], {"sample": "3.4", "reference": "1.7"})
        self.assertEqual(double_mutant["source"], "Chen2025")
        self.assertEqual(restored["outcome"], "similar")
        self.assertIn("external", restored["reference"])
        initial = {c["caseId"]: c["frame"]["counts"] for c in baseline["initialCases"]}
        sample, = high["caseIds"]
        reference, = high["reference"]["caseIds"]
        self.assertEqual((initial[sample]["Dose"], initial[reference]["Dose"]), (3, 2))
        self.assertEqual(double_mutant["reference"]["caseIds"], restored["caseIds"])
        self.assertEqual(self.model.package()[0], self.package)

    def test_missing_and_similar_do_not_inherit_each_others_meaning(self):
        first = self.doc["readouts"][2]
        outcomes = ["similar", "notReported", "notMeasured"]
        doc = {**self.doc, "readouts": [{**first, "id": label, "outcome": label} for label in outcomes]}
        result = self.load(doc)["readouts"]
        self.assertEqual([r["outcome"] for r in result], outcomes)
        self.assertEqual(result[0]["caseIds"], result[2]["caseIds"])
        self.assertNotIn("values", result[2])

    def test_withdrawn_direction_requires_the_same_objects_window_and_control(self):
        model, _, engine = compile_file(PANEL.with_name("pigments.mol"))
        # Synthetic records exercise attribution only. Each arm shares one initial case.
        row = {"id": "original", "source": "L09", "figure": "fixture", "query": "positive_qE_without_Z",
               "whenInitial": "all", "binding": {"s": "L09npq1"},
               "reference": {"whenInitial": "all", "binding": {"s": "L09WT"}},
               "readout": "amplitude", "window": "first pulse", "outcome": "lower"}
        other = dict(row, id="same-direction", source="N98")
        changes = [{"binding": {"s": "L09double"}}, {"outcome": "notMeasured"}, {"window": "later"},
                   {"reference": {"external": "wild type"}}, {"binding": "all"}]
        rows = [row, other, *[dict(other, id=str(i), **change) for i, change in enumerate(changes)]]
        doc = self.load({"version": 1, "model": model.name, "readouts": rows}, model, engine)
        finding, = withdrawn_readouts(doc["readouts"], ["L09"], row["query"])
        self.assertEqual(finding["remainingSameDirection"], ["same-direction"])

    def test_typed_sample_and_reference_can_share_a_single_initial_case(self):
        model, _, engine = compile_file(PANEL.with_name("pigments.mol"))
        row = {"id": "npq1", "source": "L09", "figure": "Fig. 4", "query": "positive_qE_without_Z",
               "whenInitial": "all", "binding": {"s": "L09npq1"},
               "reference": {"whenInitial": "all", "binding": {"s": "L09WT"}},
               "readout": "qE amplitude", "window": "after 5 min", "outcome": "lower"}
        other = {**row, "id": "double", "binding": {"s": "L09double"}}
        group = {**row, "id": "group", "binding": "all"}
        doc = {"version": 1, "model": model.name, "readouts": [row, other, group]}
        linked = self.load(doc, model, engine)["readouts"]
        self.assertEqual(len({tuple(r["caseIds"]) for r in linked}), 1)
        self.assertEqual([r["binding"] for r in linked], [{"s": "L09npq1"}, {"s": "L09double"}, "all"])
        self.assertEqual(linked[0]["reference"]["caseIds"], linked[0]["caseIds"])
        self.assertEqual(linked[0]["reference"]["binding"], {"s": "L09WT"})
        for invalid, error in (({"binding": {"s": "LuteinHigh"}}, "must belong to Series"),
                               ({"binding": {}}, "missing fields"),
                               ({"binding": {"s": "L09WT", "x": "L09npq1"}}, "unknown fields"),
                               ({"reference": {"whenInitial": "all"}}, "complete binding")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, error):
                self.load({**doc, "readouts": [{**row, **invalid}]}, model, engine)

    def test_groups_only_all_cases_and_invalid_fields(self):
        groups = [["LiExcess2002", "Li2000"]]
        groups_only = {"version": 1, "model": self.model.name, "sourceGroups": groups}
        self.assertEqual(self.load(groups_only), {**groups_only, "readouts": []})
        for invalid in (["Li2000"], [["Missing", "Li2000"]], [["Li2000"]],
                        [["Li2000", "Li2000"]], [*groups, ["Li2000", "Li2004"]]):
            with self.subTest(groups=invalid), self.assertRaises(ValueError):
                self.load({**groups_only, "sourceGroups": invalid})
        first = self.doc["readouts"][0]
        all_cases, = self.load({**self.doc, "readouts": [{**first, "whenInitial": "all"}]})["readouts"]
        self.assertEqual(len(set(all_cases["caseIds"])), 11)
        for change, error in (
            ({"whenInitial": "Dose > 3"}, "no matching initial"),
            ({"reference": {"whenInitial": "Dose > 3"}}, "no matching initial"),
            ({"reference": {"external": "WT", "whenInitial": "all"}}, "unknown fields"),
            ({"whenInitial": "occurs psbs_response >= 1"}, "current-state"),
            ({"source": "Fig4"}, "unknown source"),
            ({"query": "LowDose"}, "unknown query"),
            ({"outcome": "noEvidence"}, "unknown readout outcome"),
            ({"outcome": "notMeasured"}, "cannot carry measured"),
            ({"figure": ""}, "figure"),
            ({"addedField": True}, "unknown fields"),
            ({"values": {"sample": True, "reference": 1}}, "finite decimal or fraction"),
            ({"values": {"sample": 0, "reference": 1}}, "contradict"),
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, error):
                self.load({**self.doc, "readouts": [{**first, **change}]})
        for change, error in (({"model": "OtherModel"}, "must name model"), ({"version": True}, "version"),
                              ({"readouts": [first, first]}, "duplicate readout")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, error):
                self.load({**self.doc, **change})
