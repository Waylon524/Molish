"""Exact, scoped inputs and evidence dependencies are checked outside the wire format."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from author import compile_file
from author_readouts import affected_inputs, apply_readout_inputs, load_readouts, withdrawn_readouts
from molish import check_queries
from molish04 import dg
from test_author_properties import EXAMPLES, compile_text


PANEL = EXAMPLES / "rotary-literature"


class QuantitativeInputs(unittest.TestCase):
    def bind(self, compiled, doc):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "inputs.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            model, _, runtime = compiled
            return apply_readout_inputs(*compiled, load_readouts(path, model, runtime))

    def setup_case(self, name):
        return compile_file(PANEL / (name + ".mol")), json.loads((PANEL / (name + ".readouts.json")).read_text())

    def test_ps3_shared_origin_and_data_change(self):
        compiled, doc = self.setup_case("prior")
        model, pkg, runtime, result = self.bind(compiled, doc)
        self.assertIs(pkg, compiled[1])
        self.assertEqual(runtime.start[0][2], (0, 1080, 2477))
        rows = affected_inputs(result, ["Guo2019"], "measured_register")
        self.assertEqual([m["counter"] for m in rows], ["AngleA", "AngleB", "AngleC"])
        self.assertTrue(all("A.sample" in row["endpoints"] for row in rows))
        self.assertFalse(affected_inputs(result, ["Kubo2023"], "reference_ten"))
        doc["readouts"][1]["values"]["sample"] = "1079/10"
        model, pkg, runtime, result = self.bind(compiled, doc)
        self.assertNotEqual(pkg, compiled[1])
        self.assertEqual(result["inputReport"]["modelDigest"], dg(pkg).hex())
        self.assertEqual(check_queries(model, pkg, runtime)["queries"]["measured_register"]["verdict"], "NO")
        self.assertEqual(compiled[2].start[0][2], (0, 1080, 2477))

    def test_shared_calibration_reaches_downstream_rule(self):
        compiled, doc = self.setup_case("calibration")
        self.assertEqual(check_queries(*compiled)["queries"]["brackets_four"]["verdict"], "NO")
        model, package, runtime, result = self.bind(compiled, doc)
        self.assertEqual(runtime.start[0][2], (37, 43))
        outcome = check_queries(model, package, runtime)["queries"]["brackets_four"]
        self.assertEqual([e["rule"] for e in outcome["events"]], ["register_bracket"])
        for row in affected_inputs(result, ["Steigmiller2008"], "brackets_four"):
            self.assertIn("SpinachIntercept.sample", row["endpoints"])
        self.assertEqual(len(affected_inputs(result, ["Steigmiller2008"], "brackets_four")), 2)

    def test_scoped_mapping_relinks_case_id_and_named_events(self):
        text = (PANEL / "calibration.mol").read_text() + """
state Batch of Ecoli readonly = control, sample
initial case is(Batch, control)
initial case is(Batch, sample)
query history = occurs register_bracket >= 1
query unrelated = is(Batch, sample)
"""
        compiled = compile_text(text)
        _, doc = self.setup_case("calibration")
        for item in doc["inputs"]:
            item["whenInitial"] = "is(Batch, sample)"
        doc["readouts"][0]["reference"] = {"whenInitial": "is(Batch, control)"}
        model, pkg, runtime, result = self.bind(compiled, doc)
        case_map = result["inputReport"]["caseMap"]
        self.assertEqual(sum(a != b for a, b in case_map.items()), 1)
        self.assertEqual(sorted(s[2] for s in runtime.start), [(0, 0), (37, 43)])
        self.assertTrue(affected_inputs(result, ["Steigmiller2008"], "history"))
        self.assertFalse(affected_inputs(result, ["Steigmiller2008"], "unrelated"))
        report = check_queries(model, pkg, runtime, all_initials=True)
        self.assertEqual(set(case_map.values()), {c["caseId"] for c in report["initialCases"]})
        self.assertEqual(set(result["readouts"][0]["caseIds"]), set(case_map.values()))

    def test_exact_rational_scaling_and_invalid_inputs(self):
        compiled, doc = self.setup_case("calibration")
        doc["readouts"][1]["values"]["sample"] = "74/3"
        doc["inputs"][0]["scale"] = "3/2"
        doc["inputs"][0]["unit"] = doc["readouts"][1]["unit"] = "alternate_unit"
        self.assertEqual(self.bind(compiled, doc)[2].start[0][2][0], 37)
        for category, index, updates, error in (
                ("inputs", 0, {"frame": "different"}, "reference frame"),
                ("inputs", 0, {"unit": "energy"}, "unit"),
                ("inputs", 0, {"targetUnit": "wrong"}, "counter unit"),
                ("inputs", 0, {"scale": "1/7"}, "exact integer"),
                ("inputs", 0, {"scale": 100}, "exact integer"),
                ("inputs", 0, {"counter": "missing"}, "readonly counter"),
                ("inputs", 0, {"whenInitial": "LowFit == 0"}, "reads a mapped counter"),
                ("inputs", 0, {"take": "LowFit"}, "unknown measured endpoint"),
                ("inputs", 0, {"minus": "SpinachIntercept.sample"}, "reference frame"),
                ("readouts", 0, {"via": ["EcoliLow.sample"]}, "cyclic"),
                ("readouts", 0, {"sources": ["absent"]}, "unknown upstream source"),
                ("readouts", 0, {"whenInitial": "HighFit == 0"}, "reads a mapped counter")):
            changed = deepcopy(doc)
            changed[category][index].update(updates)
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, error):
                self.bind(compiled, changed)
        doc["inputs"].append(doc["inputs"][0])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.bind(compiled, doc)

    def test_withdrawal_compares_only_independent_compatible_directions(self):
        compiled, doc = self.setup_case("prior")
        base = dict(doc["readouts"][1], reference={"whenInitial": "all"}, outcome="higher",
                    values={"sample": 1, "reference": 0})
        same = dict(base, id="independent", source="Nath2025", sources=[])
        rows = [base, same, dict(same, id="wrongFrame", frame="anotherFrame"),
                dict(same, id="sameStructures", sources=["Guo2019"]),
                dict(same, id="singleValue", outcome="measured"),
                dict(same, id="sameFit", via=["B.sample"])]
        _, _, _, result = self.bind(compiled, {**doc, "inputs": [], "readouts": rows})
        withdrawn = withdrawn_readouts(result["readouts"], ["Kubo2023"], "measured_register")
        self.assertEqual({r["id"] for r in withdrawn}, {"B", "sameFit"})
        self.assertEqual(withdrawn[0]["remainingSameDirection"], ["independent"])
        self.assertEqual(withdrawn[1]["withdrawnEvidenceSources"], ["Kubo2023"])
        rows[0] = {**base, "outcome": "measured"}
        _, _, _, result = self.bind(compiled, {**doc, "inputs": [], "readouts": rows})
        self.assertFalse(withdrawn_readouts(result["readouts"], ["Kubo2023"], "measured_register")[0]["remainingSameDirection"])

    def test_collapsing_initials_and_mutable_counter_are_rejected(self):
        base = (PANEL / "calibration.mol").read_text()
        _, doc = self.setup_case("calibration")
        with self.assertRaisesRegex(ValueError, "collapse distinct"):
            self.bind(compile_text(base + "\ninitial case LowFit = 0\ninitial case LowFit = 1"), doc)
        with self.assertRaisesRegex(ValueError, "readonly"):
            self.bind(compile_text(base.replace("max 100 readonly", "max 100")), doc)
