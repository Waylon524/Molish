"""Structural impossibility must be attributable to the model key and the cited goals."""

import unittest

from finite03 import cbor
from molish import check_queries
from molish04 import dg, pack, parse, verify_closure, verify_key_conflict
from solver03 import bounded
from test_author_properties import EXAMPLES, compile_text


def example(name):
    return (EXAMPLES / (name + ".mol")).read_text()


def case_result(package, query, start, proof, version=7):
    core_digest = dg(parse(package, 0)[0])
    body = [core_digest, dg(parse(query, 1)[1]), 1, 1, 0, [[start, 4, proof]]]
    return pack(2, [dg(package), dg(query), pack(2, body, version)], version)


class KeyConflicts(unittest.TestCase):
    def test_examples_and_wire_sizes(self):
        for filename, name, relation, key, sizes in [
            ("competitive-inhibition", "competition", "bound", [2], (229, 181, 3)),
            ("reversible-assembly", "unique_complex", "member", [1], (237, 181, 4)),
            ("receptor-occupancy", "occupied_has_partner", "binds", [1], (281, 180, 3)),
        ]:
            with self.subTest(name=name):
                compiled = compile_text(example(filename))
                reports = [check_queries(*compiled, closure_only=legacy) for legacy in (True, False)]
                rows = [r["queries"].get(name) or r["invariants"][name]["violation"] for r in reports]
                old, new = rows
                self.assertEqual(reports[0]["modelCbor"], reports[1]["modelCbor"])
                self.assertEqual(old["queryCbor"], new["queryCbor"])
                query = bytes.fromhex(new["queryCbor"])
                case = bytes.fromhex(reports[1]["caseId"])
                results = [bytes.fromhex(r["resultCbor"]) for r in rows]
                self.assertEqual(len(verify_closure(compiled[1], query, results[0], case)), old["closureSize"])
                indices, _, _, kind = verify_key_conflict(compiled[1], query, results[1], case)
                report = new["keyConflict"]
                self.assertEqual((report["kind"], report["conditionIndices"]), (kind, indices))
                self.assertEqual((report["relation"], report["keyPositions"]), (relation, key))
                self.assertEqual((new["verdict"], new["stats"]["checks"]), ("NO", 1))
                self.assertEqual((len(results[0]), len(results[1]), len(cbor(indices))), sizes)

    def test_32_receptors_and_ligands(self):
        source = example("receptor-occupancy")
        for prefix in ("R", "L"):
            names = [f"{prefix}{i}" for i in range(1, 33)]
            source = source.replace(", ".join(names[:3]), ", ".join(names))
        compiled = compile_text(source)
        current, closure = [check_queries(*compiled, closure_only=old)["invariants"]["occupied_has_partner"]
                            for old in (False, True)]
        self.assertEqual(current["status"], "PASS")
        row = current["violation"]
        self.assertEqual((len(bytes.fromhex(row["resultCbor"])), row["keyConflict"]["kind"]), (181, "occupied and vacant"))
        self.assertEqual(row["stats"], dict(checks=1, states=1, ruleBindingsTested=0, targetBindingsTested=0))
        self.assertEqual((closure["status"], closure["violation"]["stats"]["checks"]), ("UNKNOWN", 100_000))

    def test_delete_assumptions_and_rebind_certificate(self):
        source = example("reversible-assembly")
        compiled = compile_text(source)
        report = check_queries(*compiled)
        row = report["invariants"]["unique_complex"]["violation"]
        case = bytes.fromhex(report["caseId"])
        query, result = [bytes.fromhex(row[name]) for name in ("queryCbor", "resultCbor")]
        start, = compiled[2].start
        proof, *_ = verify_key_conflict(compiled[1], query, result, case)
        for bad in (proof[:2], [0, 1, 0], [1, 0, 2], [0, 2, 1], [0, 1, 99], [0, []]):
            with self.subTest(proof=bad), self.assertRaisesRegex(ValueError, "KEY_CONFLICT_"):
                verify_key_conflict(compiled[1], query, case_result(compiled[1], query, start, bad), case)
        with self.assertRaisesRegex(ValueError, "RESULT_CASE_KIND"):
            verify_key_conflict(compiled[1], query, case_result(compiled[1], query, start, proof, 6), case)
        other_start = [[], [], []]
        with self.assertRaisesRegex(ValueError, "INITIAL"):
            verify_key_conflict(compiled[1], query, case_result(compiled[1], query, other_start, proof),
                                dg(cbor(other_start)))
        no_key = source.replace(" key(1)", "").replace("none member(s, _)", "not member(s, C1) & not member(s, C2)")
        for mutant, path in [(no_key, ["recruit"]), (source.replace(" & a != b)", ")"), [])]:
            model, package, engine = compile_text(mutant)
            row = check_queries(model, package, engine)["invariants"]["unique_complex"]
            self.assertEqual(row["status"], "FAIL")
            witness = row["violation"]
            self.assertEqual([event["rule"] for event in witness["events"]], path)
            self.assertEqual(witness["targetBinding"]["a"] == witness["targetBinding"]["b"], not path)
            new_query = bytes.fromhex(witness["queryCbor"])
            with self.assertRaisesRegex(ValueError, "RESULT_BINDING"):
                verify_key_conflict(package, new_query, result, case)
            with self.assertRaisesRegex(ValueError, "KEY_CONFLICT_"):
                verify_key_conflict(package, new_query, case_result(package, new_query, start, proof), case)

    def test_composite_key_aliasing_and_inequality(self):
        source = """model Composite
entities Node = A, B, C
dynamic entry(Node, Node, Node) key(1,3)
initial entry(A,B,C) & entry(A,C,B)
query partial = entry(A,B,C) & entry(A,C,B)
query vacancy = entry(A,B,C) & none entry(A,_,B)
query occupied = entry(A,B,C) & none entry(A,_,C)
query clash(x: Node) = entry(A,x,C) & entry(A,C,C) & C != x
query alias(x: Node, y: Node) = entry(A,x,C) & entry(A,y,C) & x != C
"""
        rows = check_queries(*compile_text(source))["queries"]
        for name in ("occupied", "clash"):
            self.assertEqual(rows[name]["keyConflict"]["keyPositions"], [1, 3])
        self.assertEqual(rows["alias"]["targetBinding"], {"x": "B", "y": "B"})
        self.assertEqual(rows["partial"]["verdict"], "YES")
        self.assertNotIn("keyConflict", rows["vacancy"])
        free_key = source.replace("none entry(A,_,B)", "none entry(A,_,A)")
        self.assertEqual(check_queries(*compile_text(free_key))["queries"]["vacancy"]["verdict"], "YES")

    def test_multiple_initials_and_budgets(self):
        compiled = compile_text(example("competitive-inhibition") + """
initial case default
initial case is(Form, product)
query each each_case = bound(Inhibitor, ActiveSite) & bound(Substrate, ActiveSite)
""")
        report = check_queries(*compiled, max_initials=1)
        any_case, each_case = (report["queries"][name] for name in ("competition", "each_case"))
        self.assertEqual((any_case["verdict"], any_case["allInitialsProved"]), ("UNKNOWN", False))
        self.assertEqual((each_case["verdict"], each_case["allInitialsProved"]), ("NO", False))
        for row in (any_case, each_case):
            case, = row["cases"]
            verify_key_conflict(compiled[1], bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"]),
                                bytes.fromhex(case["caseId"]))
        target, _ = compiled[0].queries["competition"]
        self.assertEqual(bounded(compiled[2], 0, target, [2, 10, 100, 1], compact=True), [2, 0, 5, []])
