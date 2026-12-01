"""Cross-model acceptance for optional witness observations and enum histories.

Run this file with --sizes to measure model/query/result CBOR and compact UTF-8 JSON.
"""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from author import compile_file
from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


# source, query, narrow selectors, expanded selectors, original event numbers
EXPERIMENTS = [
    ("kinesin-32", "two_steps", ("bound",), ("bound", "Phosphate"), [1, 3, 4, 6], [1, 2, 3, 4, 5, 6]),
    ("competitive-inhibition", "recovery", ("bound",), ("bound", "Form"), [1, 2, 4], [1, 2, 3, 4]),
    ("channel-gating", "transported", ("passed",), ("passed", "Gate"), [2], [1, 2]),
]


def compact_size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def size_rows():
    """Show per-view and combined overhead relative to an unmodified check report."""
    for name, query, narrow, expanded, _, _ in EXPERIMENTS:
        compiled = compile_file(EXAMPLES / (name + ".mol"))
        plain = check_queries(*compiled)
        base = compact_size(plain)
        row = plain["queries"][query]
        sizes = {
            "example": name, "query": query, "modelBytes": len(compiled[1]),
            "queryBytes": len(bytes.fromhex(row["queryCbor"])),
            "resultBytes": len(bytes.fromhex(row["resultCbor"])), "plainReportBytes": base,
        }
        for label, selection in [("narrow", narrow), ("expanded", expanded)]:
            observed = check_queries(*compiled, observations=[(query, *selection)])
            sizes[label + "ExtraBytes"] = compact_size(observed) - base
        explained = check_queries(*compiled, explain=True)
        both = check_queries(*compiled, explain=True, observations=[(query, *narrow), (query, *expanded)])
        sizes["explainReportBytes"] = compact_size(explained)
        # These three single-case reports store enum origins only in named conditions.
        for case in [*explained["queries"].values(), *(v["violation"] for v in explained["invariants"].values())]:
            guards = [e["explanation"]["conditions"] for e in case["events"]]
            for conditions in [*guards, case.get("goalConditions", [])]:
                for condition in conditions:
                    if condition["basis"] == "state":
                        del condition["sinceStep"]
        sizes["enumHistoryExtraBytes"] = sizes["explainReportBytes"] - compact_size(explained)
        sizes["explainWithBothViewsBytes"] = compact_size(both)
        yield sizes


class TraceViewAcceptance(unittest.TestCase):
    def test_views_use_original_step_numbers_and_leave_verified_packages_untouched(self):
        for name, query, narrow, expanded, narrow_steps, expanded_steps in EXPERIMENTS:
            with self.subTest(model=name):
                compiled = compile_file(EXAMPLES / (name + ".mol"))
                options = {"explain": True}
                if name == "kinesin-32":
                    options["contact_views"] = [query]
                usual = check_queries(*compiled, **options)
                report = check_queries(*compiled, **options, observations=[(query, *narrow), (query, *expanded)])
                row = report["queries"][query]
                first, second = row.pop("observations")
                for view, steps in [(first, narrow_steps), (second, expanded_steps)]:
                    self.assertEqual([event["step"] for event in view["steps"]], steps)
                    self.assertEqual([event["rule"] for event in view["steps"]],
                                     [row["events"][i - 1]["rule"] for i in steps])
                # Includes every model, query, result and any projection certificate.
                self.assertEqual(report, usual)

    def test_cli_reads_real_molecules_for_a_rule_with_an_empty_binding(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "checked.json"
            subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("molish.py")), "check",
                            str(EXAMPLES / "competitive-inhibition.mol"),
                            "--observe", "recovery", "bound", "--observe", "recovery", "bound", "Form",
                            "--observe", "locked", "bound", "--explain", "-o", str(output)],
                           check=True, capture_output=True)
            rows = json.loads(output.read_bytes())["queries"]
        target = rows["recovery"]
        release = target["observations"][0]["steps"][0]
        self.assertEqual(release["changes"], [{"name": "bound", "arguments": ["Inhibitor", "ActiveSite"],
                                               "before": True, "after": False}])
        self.assertEqual(target["events"][0]["binding"], [])
        self.assertEqual(rows["locked"]["verdict"], "NO")
        self.assertNotIn("observations", rows["locked"])
        # Product release and its endpoint both depend on conversion at fine step 3.
        for conditions in (target["events"][-1]["explanation"]["conditions"], target["goalConditions"]):
            form, = (c for c in conditions if c["test"] == "is(Form, product)")
            self.assertEqual(form["sinceStep"], 3)

    def test_repeated_phosphate_release_and_alternative_channel_opening(self):
        kinesin = compile_file(EXAMPLES / "kinesin-32.mol")
        events = check_queries(*kinesin, explain=True)["queries"]["two_steps"]["events"]
        for i in (2, 5):
            conditions = events[i]["explanation"]["conditions"]
            released, = (c for c in conditions if c["test"] == "is(Phosphate, released)")
            self.assertEqual(released["sinceStep"], i)
            self.assertEqual(events[i - 1]["rule"], "release_Pi")
        channel = compile_file(EXAMPLES / "channel-gating.mol")
        rows = check_queries(*channel, explain=True, observations=[("via_voltage", "Gate", "passed")])["queries"]
        opened, transit = rows["via_voltage"]["observations"][0]["steps"]
        self.assertEqual(opened["rule"], "open_by_voltage")
        self.assertEqual(transit["binding"], {"i": "I"})
        self.assertEqual(transit["changes"], [{"name": "passed", "arguments": ["I", "C"],
                                               "before": False, "after": True}])
        condition, = rows["via_voltage"]["events"][1]["explanation"]["conditions"]
        self.assertEqual((condition["test"], condition["sinceStep"]), ("is(Gate, open)", 1))

    def test_only_verified_initial_cases_receive_views(self):
        pool = compile_file(EXAMPLES / "resource-pool.mol")
        views = [("complete", "Incorporated")]
        all_cases = check_queries(*pool, observations=views)["queries"]["complete"]
        self.assertEqual(len(all_cases["cases"]), 2)
        for case in all_cases["cases"]:
            observed, = case["observations"]
            self.assertEqual(observed["initial"]["Incorporated"]["value"], case["frames"][0]["counts"]["Incorporated"])
            self.assertEqual(len(observed["steps"]), len(case["events"]))
        partial = check_queries(*pool, observations=views, max_initials=1)["queries"]["complete"]
        self.assertEqual(partial["verdict"], "UNKNOWN")
        self.assertNotIn("observations", partial)
        self.assertEqual(len(partial["cases"]), 1)
        self.assertIn("observations", partial["cases"][0])
        none = check_queries(*pool, observations=views, max_checks=1)["queries"]["complete"]
        self.assertEqual(none["verdict"], "UNKNOWN")
        self.assertNotIn("observations", none)

    def test_observation_on_an_invariant_counterexample(self):
        model = compile_text("""model Toggle
entities Protein = P
state Form of P = raw, processed
rule process when is(Form, raw) -> set(Form, processed)
invariant raw_only = not (is(Form, processed))
""")
        bad = check_queries(*model, observations=[("raw_only", "Form")])["invariants"]["raw_only"]
        self.assertEqual(bad["status"], "FAIL")
        edit, = bad["violation"]["observations"][0]["steps"]
        self.assertEqual((edit["step"], edit["rule"]), (1, "process"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--sizes"]:
        print(json.dumps(list(size_rows()), indent=2))
    else:
        unittest.main()
