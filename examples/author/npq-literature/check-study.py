"""Replay the papers, compare the two hypotheses, and audit evidence sensitivity."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "engine"))
from author import AuthorModel
from molish import check_queries


def compile_text(text, filename):
    model = AuthorModel()
    model.read(text, filename)
    return model, *model.package()


def byte_size(record, key):
    return len(bytes.fromhex(record[key + "Cbor"]))


def verify_panel(filename, **options):
    path = HERE / filename
    source = path.read_text(encoding="utf-8")
    model, package, engine = compile_text(source, path)
    report = check_queries(model, package, engine, all_initials=True, **options)
    expectations = [*report["expectations"].values(), *report.get("scopedExpectations", [])]
    assert expectations and all(row["status"] == "PASS" for row in expectations), filename
    assert all(q["allInitialsProved"] for q in report["queries"].values()), filename
    without_citations = "\n".join(line for line in source.splitlines()
                                  if not line.startswith(("source ", "claim ")))
    _, bare, _ = compile_text(without_citations, path)
    literature = [s for s in report["sources"].values() if s["origin"] == "literature"]
    print(f"{filename}: {len(literature)} literature records, {len(expectations)} PASS, "
          f"{len(package)} B model ({len(package) - len(bare)} B source/claim increment)")
    return report


def check_orders(history):
    study, = history["reachableBindings"]
    assert study["complete"] and not study["unknownCases"]
    rejected = {(r["binding"]["h"], r["binding"]["g"]) for r in study["rows"]
                if any(c["verdict"] == "YES" for c in r["cases"])}
    assert rejected == {("CoIncreasing", "ZEPdef"), ("Opposed", "WT")}
    print("Fixed monotone orientations with observed counterexamples:", sorted(rejected))


def check_history_withdrawal(report):
    audit, = report["sourceWithdrawals"]
    assert (audit["formalVerdict"], audit["before"], audit["after"]) == ("YES", "match", "no-match")
    premises = {p["fact"]: p["after"] for p in audit["cases"][0]["before"]["premises"]}
    assert premises["observed(GrowthHistory, VDEdef, NoGrowthShift)"]["basis"] == "missing"
    assert premises["observed(AcuteLowProbe, VDEdef, FasterTransient)"]["sources"] == ["Kalituho2007"]
    print("After Kappel2025 withdrawal: acute observation still cited; growth observation lacks support.")


def compare_early_amplitude(report):
    states = {c["caseId"]: c["frame"]["states"] for c in report["initialCases"]}
    predictions, basal = report["comparisons"]
    axes = ("Ascorbate", "Pigment", "Acidification", "PsbS")
    factorial = {i for i, s in states.items() if s["VDE"] == "functional"}
    assert len({tuple(states[i][axis] for axis in axes) for i in factorial}) == len(factorial) == 16
    assert len(states) == 17 and len(predictions["cases"]) == len(basal["cases"]) == len(states)
    assert all("UNKNOWN" not in c["verdicts"] for c in predictions["cases"] + basal["cases"])
    for comparison, count in ((predictions, 1), (basal, 0)):
        summary = comparison["summary"]
        assert summary["total"] == 16 and summary["excluded"] == 1 and summary["complete"]
        assert summary["different"] == count and summary["same"] == 16 - count
    blocked, = predictions["summary"]["discriminatingCases"]
    assert {c["factor"] for c in blocked["controls"]} == set(axes)
    case_id = blocked["caseId"]
    assert case_id in factorial
    assert tuple(states[case_id][a] for a in axes) == ("low", "retained", "permissive", "functional")
    print("Early enhanced amplitude: 1/16 factorial contexts distinguish; basal: 0/16.")
    print("Distinguishing context:", {name: states[case_id][name] for name in axes})
    for name in ("pool_only", "extra_limit"):
        query = report["queries"][name]
        case, = [c for c in query["cases"] if c["caseId"] == case_id]
        print(name, case["verdict"], f'{byte_size(query, "query")} B query, '
              f'{byte_size(query, "result")} B result covering all 17 starts')
        if case["verdict"] == "YES":
            print("  witness:", " -> ".join(e["rule"] for e in case["events"]))
        else:
            print("  unreachable proof:", case["unreachableChain"]["steps"])
    # If only bulk pigment is measured, effective availability is unresolved.
    unobserved_pool = [c["verdicts"] for c in predictions["cases"]
                       if c["caseId"] in factorial and all(states[c["caseId"]][a] == states[case_id][a]
                                                           for a in axes if a != "Pigment")]
    assert sorted(unobserved_pool) == [["NO", "NO"], ["YES", "NO"]]


if __name__ == "__main__":
    readout_path = HERE / "psbs.readouts.json"
    psbs = verify_panel("psbs.mol", readouts=readout_path, withdrawals=[("Chen2025", "appreciable_qE")])
    amplitude, impaired, restored = psbs["readouts"]
    assert amplitude["values"] == {"sample": 3.4, "reference": 1.7}
    assert amplitude["caseIds"] != amplitude["reference"]["caseIds"]
    assert (impaired["outcome"], restored["outcome"]) == ("lower", "similar")
    audit, = psbs["sourceWithdrawals"]
    assert audit["affectedWitnesses"] == 1 and audit["unknown"] == 0
    assert [r["id"] for r in audit["readouts"]] == [impaired["id"]]
    print(f"Measured contrasts: {len(psbs['readouts'])}; optional readouts file: {readout_path.stat().st_size} B")
    verify_panel("pigments.mol")
    history = verify_panel("light-history.mol", reachable_bindings=[("rejected_order", "h", "g")],
                           withdrawals=[("Kappel2025", "different_history_responses")])
    check_orders(history)
    check_history_withdrawal(history)
    verify_panel("preload-controls.mol")
    synthesis = verify_panel("synthesis.mol", compare_when="is(VDE, functional)",
                             comparisons=[("pool_only", "extra_limit"), ("basal", "basal_extra")])
    compare_early_amplitude(synthesis)
