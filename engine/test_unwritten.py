"""Check compact NO certificates against exhaustive search and the wire verifier."""

import unittest

from finite03 import cbor
from molish import check_queries
from molish04 import dg, make_query, pack, parse, replay_witness, verify_closure, verify_unwritten
from solver03 import bounded
from test_author_properties import EXAMPLES, compile_text


class UnwrittenTests(unittest.TestCase):
    def test_independent_proteins_and_backup_writer(self):
        source = (EXAMPLES / "protein-processing-32.mol").read_text()
        for size in (8, 32):
            members = ", ".join(f"P{i}" for i in range(1, size + 1))
            lines = source.replace("P32", f"P{size}").splitlines()
            lines[1] = "entities Protein = " + members
            compiled = compile_text("\n".join(lines))
            compact = check_queries(*compiled)
            previous = check_queries(*compiled, closure_only=True)
            row = compact["queries"]["blocked_one"]
            old = previous["queries"]["blocked_one"]
            self.assertEqual(compact["modelCbor"], previous["modelCbor"])
            self.assertEqual(row["queryCbor"], old["queryCbor"])
            self.assertEqual((row["verdict"], row["stats"]["states"], row["stats"]["checks"]), ("NO", 1, 1))
            self.assertEqual(compact["queries"]["other"]["events"][0]["binding"], ["P1"])
            case_id = bytes.fromhex(compact["caseId"])
            query, result = bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])
            self.assertEqual(verify_unwritten(compiled[1], query, result, case_id), 0)
            self.assertLess(len(result), 200)
            if size == 8:
                closure = verify_closure(compiled[1], query, bytes.fromhex(old["resultCbor"]), case_id)
                self.assertEqual(len(closure), 128)
            else:
                self.assertEqual(len(compiled[1]), 644)
                self.assertEqual((old["verdict"], old["stop"]), ("UNKNOWN", "state limit"))
        backup = source + "\nrule backup when is(Form, P32, precursor) -> set(Form, P32, processed)"
        row = check_queries(*compile_text(backup))["queries"]["blocked_one"]
        self.assertEqual((row["verdict"], [e["rule"] for e in row["events"]]), ("YES", ["backup"]))

    def test_tuple_writes_and_other_bindings(self):
        receptor = (EXAMPLES / "receptor-occupancy.mol").read_text() + """
query blocked_pair = binds(R2, L2) without associate(R2, L2)
query neighbor = binds(R3, L2) without associate(R2, L2)
"""
        rows = check_queries(*compile_text(receptor))["queries"]
        self.assertEqual(rows["blocked_pair"]["unwrittenCondition"]["condition"], "binds(R2, L2)")
        self.assertEqual(rows["neighbor"]["events"][0]["binding"], ["R3", "L2"])

        source = """model Tuples
entities Node = A, B
dynamic pair(Node, Node)
rule mark(p: Node, q: Node) when p != q -> add pair(p,p)
rule corner when A != B -> add pair(B,A)
query different = pair(A, B)
query constant = pair(B,A)
query same = pair(A,A) without mark(A,A)
query all_blocked = pair(A,A) without mark(A,A), mark(A,B)
query only_guard = pair(A,A) without mark(A,B)
"""
        compiled = compile_text(source)
        rows = check_queries(*compiled)["queries"]
        self.assertEqual(rows["different"]["unwrittenCondition"]["condition"], "pair(A, B)")
        self.assertEqual(rows["constant"]["events"][0]["rule"], "corner")
        self.assertEqual(rows["same"]["events"][0]["binding"], ["A", "B"])
        self.assertIn("unwrittenCondition", rows["all_blocked"])
        # mark(A,A) still has a matching effect. Its false guard must be handled by search.
        self.assertIn("closureSize", rows["only_guard"])
        reference = check_queries(*compiled, closure_only=True)["queries"]
        self.assertEqual({k: v["verdict"] for k, v in rows.items()},
                         {k: v["verdict"] for k, v in reference.items()})

    def test_multiple_initials_and_budgets(self):
        compiled = compile_text("""model Alternatives
entities Protein = A
state Form of A = off, on
initial case is(Form, off)
initial case is(Form, on)
query any some_on = is(Form, on)
query each all_off = is(Form, off)
""")
        model, package, engine = compiled
        report = check_queries(*compiled)["queries"]
        for name, verdicts in (("some_on", ["NO", "YES"]), ("all_off", ["YES", "NO"])):
            row = report[name]
            self.assertEqual([c["verdict"] for c in row["cases"]], verdicts)
            self.assertEqual(row["verdict"], verdicts[-1])
            for case in row["cases"]:
                args = (package, bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"]),
                        bytes.fromhex(case["caseId"]))
                if case["verdict"] == "YES":
                    self.assertEqual(replay_witness(*args)[1], [])
                else:
                    self.assertEqual(verify_unwritten(*args), 0)
        partial = check_queries(*compiled, max_initials=1)["queries"]["some_on"]
        self.assertEqual((partial["verdict"], partial["cases"][0]["verdict"]), ("UNKNOWN", "NO"))
        target, _ = model.queries["some_on"]
        self.assertEqual(bounded(engine, 0, target, [2, 2, 2, 1], compact=True), [2, 0, 5, []])

    def test_verifier_rechecks_the_claimed_condition_and_intervention(self):
        model, package, engine = compile_text("""model Bindings
entities Protein = A, B
state Activity of A = off, on
dynamic ready(Protein)
rule turn when is(Activity, off) -> set(Activity, on)
query ground(p: Protein) = is(Activity, off) & is(Activity, on) & ready(p) without turn
""")
        row = check_queries(model, package, engine)["queries"]["ground"]
        query, result = bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])
        start, = engine.start
        case_id = dg(cbor(start))
        index = verify_unwritten(package, query, result, case_id)
        self.assertEqual(index, 1)

        def repack(query, proof, initial=start, outer=5, inner=5):
            body = parse(parse(result, 2, 5)[2], 2, 5)
            body[1] = dg(parse(query, 1)[1])
            body[5] = [[initial, 2, proof]]
            return pack(2, [dg(package), dg(query), pack(2, body, inner)], outer)

        for bad_index in [0, 2, 3, []]:
            with self.subTest(index=bad_index), self.assertRaisesRegex(ValueError, "UNWRITTEN_CONDITION"):
                verify_unwritten(package, query, repack(query, bad_index), case_id)
        target, _ = model.queries["ground"]
        allowed = make_query(package, target)
        with self.assertRaisesRegex(ValueError, "RESULT_BINDING"):
            verify_unwritten(package, allowed, result, case_id)
        with self.assertRaisesRegex(ValueError, "UNWRITTEN_CONDITION"):
            verify_unwritten(package, allowed, repack(allowed, index), case_id)
        forbidden_entry = make_query(package, target, [[1, target[1][index][1], 1]])
        self.assertEqual(verify_unwritten(package, forbidden_entry, repack(forbidden_entry, index), case_id), index)
        with self.assertRaisesRegex(ValueError, "RESULT_CASE_KIND"):
            verify_unwritten(package, query, repack(query, index, outer=4, inner=3), case_id)
        with self.assertRaisesRegex(ValueError, "NO_CLOSURE"):
            verify_closure(package, query, result, case_id)
        wrong_initial = [[1], [], []]
        with self.assertRaisesRegex(ValueError, "INITIAL"):
            verify_unwritten(package, query, repack(query, index, initial=wrong_initial), dg(cbor(wrong_initial)))
