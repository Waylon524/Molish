"""Replay a list of ordinary Molish checks from exact input snapshots."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from author import AuthorModel
from author_readouts import distinct_keys, nonempty, object_fields
from author_verify import provenance
from molish import add_check_options, check_exit_code, check_queries


BUDGET_OPTIONS = {"maxWorlds": "max_worlds", "maxChecks": "max_checks", "maxInitials": "max_initials",
                  "bindingBudget": "binding_budget", "analysisBudget": "analysis_budget"}


class StudyOptions(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def assertion(report, spec):
    object_fields(spec, ("path", "equals"))
    path = spec["path"]
    if not isinstance(path, list) or not path:
        raise ValueError("an expectation needs a nonempty report path")
    value = report
    partial = False
    for key in path:
        if type(key) not in (int, str) or type(key) is int and key < 0:
            raise ValueError("report paths contain field names and nonnegative list indices")
        if isinstance(value, dict):
            partial |= value.get("complete") is False or value.get("verdict") == "UNKNOWN"
            if isinstance(key, str) and key in value:
                value = value[key]
                continue
        elif isinstance(value, list) and type(key) is int and key < len(value):
            value = value[key]
            continue
        if partial:
            return {**spec, "status": "UNKNOWN", "reason": "partial report"}
        raise ValueError(f"no such report path {path!r}")
    expected = spec["equals"]
    if json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True):
        status = "PASS"
    elif value in ("UNKNOWN", "undetermined") or (partial and value is None):
        status = "UNKNOWN"
    else:
        status = "FAIL"
    return {**spec, "actual": value, "status": status}


def combined_status(statuses):
    return "FAIL" if "FAIL" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "PASS"


def run_study(path, *, output=None):
    path = Path(path)
    raw = path.read_bytes()
    document = json.loads(raw, object_pairs_hook=distinct_keys)
    object_fields(document, ("version", "tasks"), ("budgets",))
    if type(document["version"]) is not int or document["version"] != 1:
        raise ValueError("expected study version 1")
    if not isinstance(document["tasks"], list) or not document["tasks"]:
        raise ValueError("study requires a nonempty task list")
    parser = StudyOptions(add_help=False, allow_abbrev=False)
    add_check_options(parser)
    budgets = document.get("budgets", {})
    object_fields(budgets, (), BUDGET_OPTIONS)
    if any(type(n) is not int or not 1 <= n < 2**32 for n in budgets.values()):
        raise ValueError("study budgets must be positive 32-bit integers")
    parser.set_defaults(**{BUDGET_OPTIONS[key]: value for key, value in budgets.items()})
    tasks, names = [], set()
    inputs = {path.resolve()}
    for task in document["tasks"]:
        object_fields(task, ("id", "model"), ("check", "readouts", "entityRefs", "expect"))
        name = nonempty(task["id"], "task id")
        if name in names:
            raise ValueError(f"duplicate study task {name}")
        names.add(name)
        try:
            args = task.get("check", [])
            if not isinstance(args, list) or not all(isinstance(s, str) for s in args):
                raise ValueError("check must be a list of command-line option strings")
            options = vars(parser.parse_args(args))
            files = {}
            # Compile and check the bytes actually hashed, even if a working file later changes.
            with tempfile.TemporaryDirectory() as temp:
                for field in ("model", "readouts", "entityRefs"):
                    if field not in task:
                        continue
                    ref = task[field]
                    object_fields(ref, ("path",), ("sha256",))
                    source = path.parent / nonempty(ref["path"], f"{field} path")
                    inputs.add(source.resolve())
                    data = source.read_bytes()
                    digest = hashlib.sha256(data).hexdigest()
                    if "sha256" in ref and digest != ref["sha256"]:
                        raise ValueError(f"{field} SHA-256 mismatch at {source}")
                    files[field] = {"path": ref["path"], "sha256": digest}
                    if field == "model":
                        model = AuthorModel()
                        model.read(data.decode("utf-8"), source)
                        if model.import_digests:
                            files[field]["imports"] = model.import_digests
                            inputs.update(source.resolve().parent / name for name in model.import_digests)
                    else:
                        snapshot = Path(temp) / (field + source.suffix)
                        snapshot.write_bytes(data)
                        options["readouts" if field == "readouts" else "entity_refs"] = snapshot
                report = check_queries(model, *model.package(), **options)
            expected = task.get("expect", [])
            if not isinstance(expected, list):
                raise ValueError("expect must be a list of report assertions")
            assertions = [assertion(report, item) for item in expected]
            code = check_exit_code(report, all_initials=options["all_initials"], compare_when=options["compare_when"])
            status = combined_status([{0: "PASS", 1: "FAIL", 3: "UNKNOWN"}[code], *(x["status"] for x in assertions)])
            limits = {key: options[option] for key, option in BUDGET_OPTIONS.items()}
            if limits["maxInitials"] is None:
                limits["maxInitials"] = len(report["initialCases"]) if "initialCases" in report else 1
            tasks.append({"id": name, "inputs": files, "check": args, "budgets": limits, "assertions": assertions,
                          "status": status, "report": report})
        except (OSError, ValueError) as error:
            raise ValueError(f"study task {name}: {error}") from None
    result = {"version": 1, "provenance": provenance(), "studyDigest": hashlib.sha256(raw).hexdigest(),
              "status": combined_status([task["status"] for task in tasks]), "tasks": tasks}
    if output is not None:
        output = Path(output)
        if output.resolve() in inputs:
            raise ValueError("output would overwrite a study input")
        # Replace the report only after every input and task has been processed.
        stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False)
        pending = Path(stream.name)
        try:
            with stream:
                json.dump(result, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
            os.replace(pending, output)
        finally:
            pending.unlink(missing_ok=True)
    return result
