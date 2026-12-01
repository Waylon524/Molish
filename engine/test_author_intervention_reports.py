"""Cross-model acceptance; run with --sizes for incremental CBOR and compact JSON sizes."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from author import compile_file
from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


PAIRS = (
    ("channel-gating", "transported", "via_voltage", "remains-reachable"),
    ("channel-gating", "transported", "without_opening", "blocked"),
    ("protein-activation", "activation", "without_processing", "blocked"),
)


def compact(data):
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def size_report():
    comparisons = []
    for name, baseline, intervention, _ in PAIRS:
        compiled = compile_file(EXAMPLES / (name + ".mol"))
        plain = check_queries(*compiled)
        compared = check_queries(*compiled, comparisons=[(baseline, intervention)])
        comparisons.append({"model": name, "baseline": baseline, "intervention": intervention,
                            "extraReportBytes": len(compact(compared)) - len(compact(plain))})

    # The same case may appear under both the selected top-level outcome and cases[].
    def remove_new_origins(item):
        if isinstance(item, list):
            for child in item:
                remove_new_origins(child)
        elif isinstance(item, dict):
            if item.get("basis") == "counter comparison":
                item.pop("sinceStep", None)
            for child in item.values():
                remove_new_origins(child)

    histories = {}
    for name in ("resource-pool", "dimerization", "compartment-transfer"):
        report = check_queries(*compile_file(EXAMPLES / (name + ".mol")), explain=True)
        size = len(compact(report))
        remove_new_origins(report)
        histories[name] = size - len(compact(report))

    source = (EXAMPLES / "protein-activation.mol").read_text()
    original = "\n".join(line for line in source.splitlines()
                         if not line.startswith(("expect ", "query without_")))
    before = check_queries(*compile_text(original))
    blocked = "query without_processing = is(Activity, active) without process"
    after = check_queries(*compile_text(original + "\n" + blocked))
    if before["modelCbor"] != after["modelCbor"] or before["queries"]["activation"] != after["queries"]["activation"]:
        raise AssertionError("Appending an intervention changed its baseline")
    new = after["queries"]["without_processing"]
    return {"comparisons": comparisons, "counterSinceStepExtraBytes": histories,
            "addedProteinIntervention": {"queryBytes": len(bytes.fromhex(new["queryCbor"])),
                                         "resultBytes": len(bytes.fromhex(new["resultCbor"])),
                                         "solverChecks": new["stats"]["checks"],
                                         "extraReportBytes": len(compact(after)) - len(compact(before))}}


class InterventionReports(unittest.TestCase):
    def test_cli_pairs_reference_verified_cases_and_preserve_other_report_bytes(self):
        for name in ("channel-gating", "protein-activation"):
            source = EXAMPLES / (name + ".mol")
            cmd = [sys.executable, "-B", str(Path(__file__).with_name("molish.py")), "check", str(source)]
            pairs = [p for p in PAIRS if p[0] == name]
            with TemporaryDirectory() as folder:
                out = Path(folder) / "checked.json"
                subprocess.run(cmd + ["-o", str(out)], check=True, capture_output=True)
                plain = json.loads(out.read_bytes())
                opts = [arg for _, base, target, _ in pairs for arg in ("--compare", base, target)]
                subprocess.run(cmd + opts + ["-o", str(out)], check=True, capture_output=True)
                checked = json.loads(out.read_bytes())
            summaries = checked.pop("comparisons")
            self.assertEqual(compact(checked), compact(plain))
            self.assertEqual(len(pairs), len(summaries))
            for (_, baseline, intervention, outcome), summary in zip(pairs, summaries):
                self.assertEqual((summary["baseline"], summary["intervention"]), (baseline, intervention))
                case, = summary["cases"]
                self.assertEqual((case["caseId"], case["outcome"]), (checked["caseId"], outcome))
                self.assertEqual(case["verdicts"], [checked["queries"][q]["verdict"] for q in (baseline, intervention)])
                under_test = checked["queries"][intervention]
                if outcome == "blocked":
                    self.assertIn("unreachableChain", under_test)
                else:
                    self.assertEqual([e["rule"] for e in under_test["events"]], ["open_by_voltage", "transit"])

    def test_aggregate_witnesses_can_belong_to_different_initials(self):
        model = compile_text("""model Cases
entities Protein = P
state Medium of P readonly = a, b
state Ready of P = off, on
initial case is(Medium, a)
initial case is(Medium, b)
rule start_a when is(Medium, a) -> set(Ready, on)
rule start_b when is(Medium, b) -> set(Ready, on)
query baseline = is(Ready, on)
query restricted = is(Ready, on) without start_a
""")
        pair = [("baseline", "restricted")]
        report = check_queries(*model, comparisons=pair)
        summary, = report["comparisons"]
        self.assertEqual(summary["verdicts"], ["YES", "YES"])
        self.assertCountEqual([c["outcome"] for c in summary["cases"]], ["blocked", "undetermined"])
        self.assertCountEqual([c["caseId"] for c in summary["cases"]], [c["caseId"] for c in report["initialCases"]])
        limited, = check_queries(*model, comparisons=pair, max_checks=1)["comparisons"]
        self.assertEqual(limited["verdicts"], ["UNKNOWN", "UNKNOWN"])
        self.assertTrue(all(c["outcome"] == "undetermined" for c in limited["cases"]))

    def test_reachable_goals_can_name_different_entities(self):
        model = compile_text("""model Hits
entities Protein = P, Q
state Form of Protein = off, on
rule turn(p: Protein) when is(Form, p, off) -> set(Form, p, on)
query first(p: Protein) = is(Form, p, on)
query other(q: Protein) = is(Form, q, on) without turn(P)
""")
        summary, = check_queries(*model, comparisons=[("first", "other")])["comparisons"]
        case, = summary["cases"]
        self.assertEqual(case["outcome"], "remains-reachable")
        self.assertEqual(case["bindings"], [{"p": "P"}, {"q": "Q"}])
        self.assertIs(case["sameBinding"], False)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sizes"]:
        print(json.dumps(size_report(), indent=2))
    else:
        unittest.main()
