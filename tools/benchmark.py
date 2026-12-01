"""Run with `python3 tools/benchmark.py` from a checkout or unpacked release.

Each workload uses a fresh process and a temporary report. Elapsed time includes
Python startup, compilation, checking and JSON output. Peak resident bytes come
from that process on Linux/macOS and are null on other platforms. Repeat on the
target machine to measure variability.

CBOR sizes count each different byte string once per field, including nested
reports and projections. resultCbor includes the result envelope even for an
UNKNOWN. storyCbor and certificateCbor measure the extra evidence for a story
and a contact projection. The JSON size includes hex encoding and display
data. Verdict counts cover named queries and invariant violations per task.
"""

import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "engine" / "molish.py"
EXAMPLES = ROOT / "examples" / "author"
WORKLOADS = [
    ("kinesin-32", ["check", "kinesin-32.mol", "--contacts", "two_steps"], 0),
    ("competitive-inhibition", ["check", "competitive-inhibition.mol"], 0),
    ("five-task-study", ["study", "mechanism-checks.study.json"], 0),
    ("kinesin-check-limit", ["check", "kinesin-32.mol", "--max-checks", "1"], 3),
]
CBOR_FIELDS = ("modelCbor", "queryCbor", "resultCbor", "storyCbor", "certificateCbor")


def cbor_sizes(report):
    """Sum distinct raw byte strings per field across the entire report."""
    blobs = {field: set() for field in CBOR_FIELDS}
    pending = [report]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                if key in blobs:
                    blobs[key].add(bytes.fromhex(value))
                elif isinstance(value, (list, dict)):
                    pending.append(value)
        elif isinstance(node, list):
            pending.extend(node)
    return {field: sum(map(len, contents)) for field, contents in blobs.items()}


def measure(name, args, expected_code, destination):
    command = [sys.executable, "-B", str(CLI), *args, "-o", str(destination)]
    start = time.perf_counter()
    peak_bytes = None
    with subprocess.Popen(command, cwd=EXAMPLES, stdout=subprocess.DEVNULL) as process:
        if sys.platform in ("darwin", "linux"):
            _, status, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
            peak_bytes = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        else:
            process.wait()
    seconds = time.perf_counter() - start
    if process.returncode != expected_code:
        raise RuntimeError(f"{name}: expected exit {expected_code}, got {process.returncode}")
    report = json.loads(destination.read_bytes())
    checks = [task["report"] for task in report["tasks"]] if "tasks" in report else [report]
    counts = {"YES": 0, "NO": 0, "UNKNOWN": 0}
    for check in checks:
        for query in check["queries"].values():
            counts[query["verdict"]] += 1
        for invariant in check["invariants"].values():
            counts[invariant["violation"]["verdict"]] += 1
    if bool(counts["UNKNOWN"]) != (expected_code == 3):
        raise RuntimeError(f"{name}: unexpected query and invariant results {counts}")
    return {"workload": name, "exitCode": process.returncode, "elapsedSeconds": round(seconds, 4),
            "peakResidentBytes": peak_bytes, "reportBytes": destination.stat().st_size,
            "distinctCborBytes": cbor_sizes(report), "queryAndViolationVerdicts": counts}


def main():
    version = subprocess.check_output([sys.executable, "-B", str(CLI), "--version"], text=True).strip()
    with tempfile.TemporaryDirectory() as temp:
        rows = [measure(name, args, code, Path(temp) / (name + ".json"))
                for name, args, code in WORKLOADS]
    print(json.dumps({"tool": version, "python": platform.python_version(), "os": platform.system(),
                      "architecture": platform.machine(), "workloads": rows}, indent=2))


if __name__ == "__main__":
    main()
