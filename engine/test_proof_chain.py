"""Negative chains must cover all matching writers, even after a model change."""

import unittest
from unittest.mock import patch

from finite03 import cbor
from molish import check_queries
from molish04 import dg, pack, parse, replay_witness, verify_chain, verify_closure
from solver03 import bounded
from test_author_properties import EXAMPLES, compile_text


BRANCHES = """model Routes
entities Carrier = C
entities Ion = I, J
state Gate of C = closed, open
state Prepared of C = no, yes
state Alternate of C = no, yes
dynamic arrived(Ion)
rule open_gate when is(Gate, closed) -> set(Gate, open)
rule prepare when is(Gate, open) -> set(Prepared, yes)
rule enable_other when is(Gate, open) -> set(Alternate, yes)
rule first(i: Ion) when is(Prepared, yes) -> add arrived(i)
rule second(i: Ion) when is(Alternate, yes) -> add arrived(i)
query result = arrived(I) without entering is(Gate, open)
"""


def result_bytes(report, name):
    row = report["queries"][name]
    return bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])


def chain_result(package, query, start, proof, version=6):
    core = parse(package, 0)[0]
    body = [dg(core), dg(parse(query, 1)[1]), 1, 1, 0, [[start, 3, proof]]]
    return pack(2, [dg(package), dg(query), pack(2, body, version)], version)


class ProofChains(unittest.TestCase):
    def test_identical_inputs_and_certificate_sizes(self):
        for filename, name, writer, sizes in [
            ("protein-activation", "without_processed_state", "activate", (181, 180)),
            ("channel-gating", "without_opening", "transit", (179, 179)),
        ]:
            compiled = compile_text((EXAMPLES / (filename + ".mol")).read_text())
            normal = check_queries(*compiled)
            closure = check_queries(*compiled, closure_only=True)
            package = compiled[1]
            case = bytes.fromhex(normal["caseId"])
            query, result = result_bytes(normal, name)
            original_query, old_result = result_bytes(closure, name)
            self.assertEqual(normal["modelCbor"], closure["modelCbor"])
            self.assertEqual(query, original_query)
            self.assertEqual((len(old_result), len(result)), sizes)
            self.assertEqual(result_bytes(check_queries(*compiled, explain=True), name), (query, result))
            with patch("solver03.find_chain", side_effect=AssertionError("verifier called discovery")):
                _, checked = verify_chain(package, query, result, case)
                self.assertEqual(len(checked), 2)
                self.assertEqual(len(verify_closure(package, query, old_result, case)), 1)
            steps = normal["queries"][name]["unreachableChain"]["steps"]
            self.assertEqual((steps[0]["reason"], steps[1]["writers"][0]["rule"]), ("entry forbidden", writer))
            self.assertEqual(check_queries(*compiled, max_checks=1)["queries"][name]["verdict"], "UNKNOWN")
            bypass = ("rule bypass when is(Form, precursor) -> set(Activity, active)" if writer == "activate"
                      else "rule bypass(i: Ion) when is(Gate, closed) -> add passed(i, C)")
            changed = compile_text((EXAMPLES / (filename + ".mol")).read_text() + "\n" + bypass)
            row = check_queries(*changed)["queries"][name]
            self.assertEqual((row["verdict"], [e["rule"] for e in row["events"]]), ("YES", ["bypass"]))

    def test_shared_premise_branches_and_forged_chains(self):
        model, package, engine = compile_text(BRANCHES)
        report = check_queries(model, package, engine)
        row = report["queries"]["result"]
        steps = row["unreachableChain"]["steps"]
        self.assertEqual([s["condition"] for s in steps],
                         ["is(Gate, open)", "is(Prepared, yes)", "is(Alternate, yes)", "arrived(I)"])
        self.assertEqual([s["writers"][0]["blockedBy"] for s in steps[1:3]], [[0], [0]])
        self.assertEqual([(w["rule"], w["arguments"], w["blockedBy"]) for w in steps[3]["writers"]],
                         [("first", ["I"], [1]), ("second", ["I"], [2])])
        query, result = result_bytes(report, "result")
        start, = engine.start
        case_id = dg(cbor(start))
        body = parse(parse(result, 2, 6)[2], 2, 6)
        root, gate, prepared, alternate = body[5][0][2]
        target, disabled = model.queries["result"]
        forbid = model.forbidden(disabled)
        legacy = bounded(engine, 0, target, [1, 32, 100, 4096], forbid)
        closure_bytes = len(cbor(legacy[3][0]))
        self.assertLess(closure_bytes, len(cbor(body[5][0])))
        self.assertEqual(bounded(engine, 0, target, [1, 32, 100, closure_bytes], forbid, compact=True), legacy)
        for invalid in ([root, gate, prepared], [root, prepared, gate, alternate],
                        [root, gate, gate, prepared, alternate], [1, gate],
                        [root, [0, gate[1], 0], prepared, alternate], [root, [7, 1, 0]]):
            with self.subTest(proof=invalid), self.assertRaisesRegex(ValueError, "CHAIN_"):
                verify_chain(package, query, chain_result(package, query, start, invalid), case_id)
        with self.assertRaisesRegex(ValueError, "RESULT_CASE_KIND"):
            verify_chain(package, query, chain_result(package, query, start, body[5][0][2], 5), case_id)
        with self.assertRaisesRegex(ValueError, "NO_WITNESS"):
            verify_chain(package, query, result, bytes(32))
        for override in ["\nrule bypass when is(Gate, closed) -> add arrived(I)",
                         "\ninitial is(Alternate, yes)"]:
            changed = compile_text(BRANCHES + override)
            newer = check_queries(*changed)
            self.assertEqual(newer["queries"]["result"]["verdict"], "YES")
            new_query, _ = result_bytes(newer, "result")
            new_start, = changed[2].start
            with self.assertRaisesRegex(ValueError, "RESULT_BINDING"):
                verify_chain(changed[1], new_query, result, case_id)
            # Rebinding every digest still cannot make the original argument true.
            forged = chain_result(changed[1], new_query, new_start, body[5][0][2])
            with self.assertRaisesRegex(ValueError, "CHAIN_"):
                verify_chain(changed[1], new_query, forged, dg(cbor(new_start)))

    def test_bindings_cycles_and_case_budget(self):
        source = """model Binding
entities Node = A, B
dynamic ready(Node)
dynamic done(Node)
initial ready(B)
rule finish(p: Node) when ready(p) -> add done(p)
query result = done(A)
"""
        model, package, engine = compile_text(source)
        report = check_queries(model, package, engine)
        steps = report["queries"]["result"]["unreachableChain"]["steps"]
        self.assertEqual(steps[0]["condition"], "ready(A)")
        self.assertEqual(steps[1]["writers"][0]["arguments"], ["A"])
        target, _ = model.queries["result"]
        self.assertEqual(bounded(engine, 0, target, [1, 8, 40, 1], compact=True), [2, 0, 5, []])
        cycle = source + "\nrule cycle(p: Node) when done(p) -> add ready(p)"
        row = check_queries(*compile_text(cycle))["queries"]["result"]
        self.assertEqual((row["verdict"], row["closureSize"]), ("NO", 2))
        free = source.replace("finish(p: Node) when ready(p)", "finish(p: Node, q: Node) when ready(q)")
        row = check_queries(*compile_text(free))["queries"]["result"]
        self.assertEqual((row["verdict"], row["events"][0]["binding"]), ("YES", ["A", "B"]))

    def test_multi_initial_mixed_proof_and_partial_coverage(self):
        source = (EXAMPLES / "channel-gating.mol").read_text() + """
initial case default
initial case is(Gate, open)
"""
        compiled = compile_text(source)
        for max_initials in (1, 2):
            report = check_queries(*compiled, max_initials=max_initials)
            row = report["queries"]["without_opening"]
            query, result = result_bytes(report, "without_opening")
            first = row["cases"][0]
            verify_chain(compiled[1], query, result, bytes.fromhex(first["caseId"]))
            if max_initials == 1:
                self.assertEqual((row["verdict"], row["allInitialsProved"]), ("UNKNOWN", False))
            else:
                self.assertEqual(row["verdict"], "YES")
                _, events, _, _ = replay_witness(compiled[1], query, result, bytes.fromhex(row["cases"][1]["caseId"]))
                self.assertEqual(len(events), 1)
