# Offline verification

Molish publishes the tool version, engine build identifier and report format in the top-level `provenance` of CLI JSON output. Check reports record SHA-256 for every source or sidecar actually read. Study reports record the manifest digest, per-task input digests, options, budgets and assertions. Keep the input files, the report and the producing release. The example below runs from the release directory with the installed `molish` command.

```sh
molish study examples/author/mechanism-checks.study.json -o study.json
molish verify study.json --study examples/author/mechanism-checks.study.json

molish check examples/author/channel-gating.mol --must-reach transported -o gate.json
molish verify gate.json --source examples/author/channel-gating.mol --check-options --must-reach transported
```

**Reproducing JSON.** Supply the original trusted manifest or source. For a single check, supply any original `--readouts` and `--entity-refs` paths and put all original nondefault check options after `--check-options`. Verification recomputes the report, including ordinary certificate checks, and compares every JSON value. Whitespace and object key order are immaterial. It rejects mismatched tool/build identity or changed inputs, including a source comment. Keep the exact producing package for byte-reproducible JSON across upgrades. The v2.0 CLI records tool version `2.0.0` and report format `2`. Use the producing build for full-report verification. The verifier checks count and capacity bounds (cases 7 and 8), composite proofs (case 9) and induction theorems (envelopes 15 and 16). Cases 10–12 check controller potentials, congruences and population orbits. Envelopes 17–25 cover numerical assertions, event properties, safety refinement and open worlds. Locally imported modules are hashed under `provenance.sha256.imports`. A study stores the same relative paths and hashes under `inputs.model.imports` for each task.

**Checking submitted binary proofs.** Supply the trusted model and exact question bytes, not only a model digest. Extract the hexadecimal `modelCbor`, `queryCbor` and `resultCbor` fields to three binary files. For example:

```sh
python3 - <<'PY'
import json
from pathlib import Path
report = json.loads(Path("gate.json").read_bytes())
query = report["queries"]["transported"]
for filename, hex_text in (("gate.cbor", report["modelCbor"]),
                           ("question.cbor", query["queryCbor"]),
                           ("result.cbor", query["resultCbor"])):
    Path(filename).write_bytes(bytes.fromhex(hex_text))
PY
molish verify result.cbor --model gate.cbor --query question.cbor
```

For induction, arithmetic, event properties and simulation, extract the query and result from the corresponding entry in `theorems`, `numericProperties`, `properties` or `refinements`. For an open-world query, supply the compiled family and the top-level question and result. The verifier reconstructs each world before checking its certificate. For composite proofs, extract the ordinary state query and result. The binary verifier checks each proof step against the supplied model without trusting the author names in a JSON report.

This mode checks submitted bound state/temporal certificates, their distinct initial cases, coverage and aggregate verdict without searching for a witness. For a `mustReach` query it verifies **one** supplied AF case certificate. Its printed verdict applies to that initial state. Use the study/check report for all initial cases, story reduction, sidecars and presentation fields. Neither mode authenticates the publisher. Exchange the authoritative inputs or their hashes through a trusted channel.

| Exit | `verify` meaning |
|---|---|
| 0 | Report reproduced with satisfied requirements, or a binary certificate proved YES, NO or CONTINGENT |
| 1 | Report reproduced with a failed expectation |
| 2 | Malformed or mismatched artifact, unavailable input, unsupported version or invalid invocation |
| 3 | Report reproduced with an unresolved requirement, a check report contains an unresolved primary query, or a binary result is UNKNOWN |

Study manifests define which assertions are required. A release consumer should declare each required conclusion explicitly using `expect` or a study assertion. A bare query in exploratory `check` output can be UNKNOWN with exit 0. A verified binary NO is a sound negative answer; downstream acceptance still depends on the question the consumer required.
