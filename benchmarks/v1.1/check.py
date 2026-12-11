"""Replay the 78 published reachability queries against a Molish CLI, optionally reproducing v1.1 bytes."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent


def replay(cli, work, *, exact=False):
    def run(*args):
        subprocess.run([sys.executable, "-B", cli, *args], check=True, cwd=work, stdout=subprocess.DEVNULL)

    def blob(hex_data, expected_hash, filename):
        data = bytes.fromhex(hex_data)
        if exact and sha256(data).hexdigest() != expected_hash:
            raise ValueError(f"{source.name}: {filename} digest mismatch")
        (work / filename).write_bytes(data)
        return len(data)

    outcomes, paired = Counter(), Counter()
    for model in json.loads((HERE / "reachability.json").read_text()):
        source = HERE / model["source"]
        run("check", source, "-o", "report.json")
        report = json.loads((work / "report.json").read_bytes())
        blob(report["modelCbor"], model["modelSha256"], "model.cbor")
        if report["queries"].keys() != model["queries"].keys():
            raise ValueError(f"{source.name}: query set changed")
        for name, ref in model["queries"].items():
            q = report["queries"][name]
            verdict = q["verdict"]
            blob(q["queryCbor"], ref["querySha256"], "query.cbor")
            size = blob(q["resultCbor"], ref["resultSha256"], "result.cbor")
            if ((exact and size != ref["resultBytes"]) or verdict != ref["v1.1"] or
                    (verdict == "YES" and len(q["events"]) != ref["referenceShortestSteps"])):
                raise ValueError(f"{source.name}: unexpected result for {name}")
            run("verify", "result.cbor", "--model", "model.cbor", "--query", "query.cbor")
            outcomes[verdict] += 1
            if ref["bioNetGenWithAnalysis"] is not None:
                if verdict != ref["bioNetGenWithAnalysis"]:
                    raise ValueError(f"{source.name}: BioNetGen disagrees on {name}")
                paired[verdict] += 1
    if outcomes != {"YES": 47, "NO": 31} or paired != {"YES": 23, "NO": 23}:
        raise ValueError(f"Incomplete benchmark: {outcomes}, paired {paired}")
    print("Verified 78/78 certificates (47 YES, 31 NO). BioNetGen comparison: 46/46 (23 YES, 23 NO).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=HERE.parents[1] / "bin/molish")
    parser.add_argument("--exact", action="store_true", help="also require byte-for-byte v1.1 artifacts")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        replay(args.cli.resolve(), Path(tmp), exact=args.exact)
