"""Check five physiology examples and in-memory controls. Sizes are decoded CBOR bytes."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "engine"))
from author import AuthorModel
from molish import check_queries


def check(source, **options):
    model = AuthorModel()
    model.read(source, "trial.mol")
    return check_queries(model, *model.package(), **options)


def size(row, field):
    return len(bytes.fromhex(row[field + "Cbor"]))


def rule_line(source, rule):
    line, = [line for line in source.splitlines() if line.startswith(("rule " + rule + " ", "rule " + rule + "("))]
    return line


def alter_rule(source, rule, old, new):
    line = rule_line(source, rule)
    assert line.count(old) == 1
    return source.replace(line, line.replace(old, new))


def matrices(name, rule, remove, replace, queries, factor, baseline_yes, faulty_yes):
    source = (HERE / (name + ".mol")).read_text()
    for label, text, expected in [("normal", source, baseline_yes),
                                  ("fault", alter_rule(source, rule, remove, replace), faulty_yes)]:
        unscoped = "\n".join(line for line in text.splitlines() if " when initial " not in line)
        ordinary, scoped, full = check(unscoped), check(text), check(unscoped, all_initials=True)
        contexts = {c["caseId"]: (factor(c["frame"]), c["frame"]["states"]["Drive"])
                    for c in full["initialCases"]}
        assert len(set(contexts.values())) == 4
        assert ordinary["modelCbor"] == scoped["modelCbor"]
        direct = scoped["queries"][queries[0]]
        assert direct["queryCbor"] == full["queries"][queries[0]]["queryCbor"]
        assert direct["resultCbor"] == full["queries"][queries[0]]["resultCbor"]
        failed = {c["caseId"] for row in scoped["scopedExpectations"] for c in row["cases"]
                  if c["status"] == "FAIL"}
        assert {contexts[c] for c in failed} == baseline_yes.symmetric_difference(expected)
        for target, aggregate in zip(queries, ("YES", "NO")):
            base, covered = ordinary["queries"][target], full["queries"][target]
            assert base["verdict"] == covered["verdict"] == aggregate
            cells = {contexts[c["caseId"]]: c["verdict"] for c in covered["cases"]}
            assert len(cells) == 4 and all(v == ("YES" if k in expected else "NO") for k, v in cells.items())
            assert base["queryCbor"] == covered["queryCbor"]
            print(name, label, target, aggregate, sorted(cells.items()), "query B", size(base, "query"),
                  "result B (default/all)", size(base, "result"), size(covered, "result"))


def event_probes(name, rule, target, old, new, clone_name, precondition, instance=None):
    source = (HERE / (name + ".mol")).read_text()
    for label, text, expected in [("normal", source, "NO"), ("fault", alter_rule(source, rule, old, new), "YES")]:
        concrete = f"\nquery fixed_event = occurs {rule}({instance}) when ({precondition}) >= 1\n" if instance else ""
        plain = check(text + concrete, explain=True)
        assert plain["expectations"][target]["status"] == ("PASS" if label == "normal" else "FAIL")
        assert all(row["status"] == "PASS" for key, row in plain["expectations"].items() if key != target)
        native = plain["queries"]["fixed_event" if instance else target]
        original = rule_line(text, rule)
        guards, effects = original.split(" when ")[1].split(" -> ")
        if instance:  # Specialize only this added probe to the chosen pigment.
            guards = guards.replace(", p,", f", {instance},")
            effects = effects.replace(", p,", f", {instance},")
        clone = f"rule {clone_name} when {guards} & {precondition} -> {effects}"
        probed = check(text.replace(original, original + "\n" + clone)
                       + f"\nquery flagged = occurs {clone_name} >= 1\n")
        row = probed["queries"]["flagged"]
        assert row["verdict"] == native["verdict"] == expected
        if expected == "YES":
            assert row["events"][-1]["rule"] == clone_name
            before = row["frames"][-2]
            if instance:
                assert before["states"]["Acidity"] == "relaxed"
            else:
                assert before["counts"]["cGMP"] == 1
            match, = native["goalConditions"]
            assert match["matchingSteps"] == [len(row["events"])] and match["preStateSteps"] == [len(row["events"])-1]
            assert native["events"][-1]["rule"] == rule
        print(name, label, expected, "model B (base/probe)", size(plain, "model"), size(probed, "model"),
              "native query/result B", size(native, "query"), size(native, "result"),
              "cloned query/result B", size(row, "query"), size(row, "result"))


def atp_at_start_and_end():
    source = (HERE / "ventricular-calcium-clearance.mol").read_text()
    report = check(source + "\nquery terminal_zero = occurs release >= 1 & Free == 0 & ATP == 0 & is(Drive, balanced)\n",
                   all_initials=True)
    initial = {c["caseId"]: c["frame"] for c in report["initialCases"]}
    result = report["queries"]["terminal_zero"]
    at_balance = {initial[c["caseId"]]["counts"]["ATP"]: c for c in result["cases"]
                  if initial[c["caseId"]]["states"]["Drive"] == "balanced"}
    assert at_balance[0]["verdict"] == "NO"
    assert [e["rule"] for e in at_balance[1]["events"]] == ["release", "reuptake"]
    assert at_balance[1]["frames"][-1]["counts"]["ATP"] == 0
    print("terminal_zero at balance: initially 0 ATP NO, initially 1 ATP YES;",
          "query/result B", size(result, "query"), size(result, "result"))


def pulse_memory():
    source = (HERE / "phytochrome-pulses.mol").read_text()
    legacy = source.replace("counter Pulses", "state LastPulse of Seedling = none_yet, red_light, far_red_light\ncounter Pulses")
    for rule, pulse in [("red", "red_light"), ("far_red", "far_red_light")]:
        line = rule_line(legacy, rule)
        legacy = legacy.replace(line, line + f" & set(LastPulse, {pulse})")
        legacy = legacy.replace(f"latest(red, far_red) == {rule} &", f"is(LastPulse, {pulse}) &")
    for kind, text in [("native", source), ("manual", legacy)]:
        normal = check(text)
        assert all(x["status"] == "PASS" for x in normal["invariants"].values())
        faulty = check(alter_rule(text, "far_red", " & set(Form, Pr)", ""), explain=True)
        latest = faulty["invariants"]["latest_far_red"]
        row = latest["violation"]
        assert latest["status"] == "FAIL" and [e["rule"] for e in row["events"]] == ["red", "far_red"]
        assert row["frames"][-1]["states"]["Form"] == "Pfr"
        baseline = normal["invariants"]["latest_far_red"]["violation"]
        print("phytochrome-pulses", kind, "model B", size(normal, "model"), "normal/fault query/result B",
              [(size(r, "query"), size(r, "result")) for r in (baseline, row)])

    source = (HERE / "channel-gating.mol").read_text()
    latest_text = "latest(open_by_signal, open_by_voltage) == open_by_signal"
    augmented = source.replace(latest_text, "is(LastOpen, signal)").replace(
        "dynamic passed(", "state LastOpen of C = none_yet, signal, voltage\ndynamic passed(")
    for mode in ("signal", "voltage"):
        augmented = alter_rule(augmented, "open_by_" + mode, "set(Gate, open)", f"set(Gate, open) & set(LastOpen, {mode})")
    path = "sequence open_by_voltage then close then open_by_signal then transit & occurs open_by_voltage == 1"
    report = check(augmented + f"\nquery latest_signal = {path} & is(LastOpen, signal)\n"
                   + f"query latest_voltage = {path} & is(LastOpen, voltage)\n")
    assert [report["queries"][n]["verdict"] for n in ("latest_signal", "latest_voltage")] == ["YES", "NO"]
    native = check(source, explain=True)
    witness = native["queries"]["signal_after_transit"]
    assert [e["rule"] for e in witness["events"]] == ["open_by_voltage", "close", "open_by_signal", "transit"]
    condition, = [c for c in witness["goalConditions"] if c["basis"] == "latest event"]
    assert condition["matchingSteps"] == [3]
    print("channel-gating model B (with/without LastOpen)", size(report, "model"), size(native, "model"))


if __name__ == "__main__":
    matrices("guard-cell-aba", "net_efflux", " & is(Drive, outward)", "",
             ("exported", "every_case_exports"), lambda frame: frame["states"]["ABA"],
             {("present", "outward")}, {("present", "outward"), ("present", "balanced")})
    matrices("ventricular-calcium-clearance", "extrude", "is(Drive, outward_Ca)", "is(Drive, balanced)",
             ("cleared", "clears_in_every_case"), lambda frame: frame["counts"]["ATP"],
             {(1, "balanced"), (1, "outward_Ca"), (0, "outward_Ca")},
             {(1, "balanced"), (1, "outward_Ca"), (0, "balanced")})
    atp_at_start_and_end()
    event_probes("rod-phototransduction", "close", "early_close", "cGMP == 0", "cGMP <= 1", "close_high", "cGMP >= 1")
    event_probes("xanthophyll-cycle", "de_az", "relaxed_synthesis", "is(Acidity, acidic) & ", "", "de_az_relaxed",
                 "is(Acidity, relaxed)", instance="X1")
    pulse_memory()
