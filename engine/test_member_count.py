"""Member counts in state queries, witnesses, closures and query-local histories."""

import unittest

from member_count import VERSION
from molish import check_queries
from molish04 import make_result, pack, parse, replay_witness, verify_closure, verify_query
from test_author_properties import EXAMPLES, compile_text


class MemberCounts(unittest.TestCase):
    def test_fields_comparisons_empty_matches_and_legacy_relation_name(self):
        source = """model Counted
entities Part = A, B, C
state Form of Part = raw, primed, ready
static count(Part)
fact count(A)
initial is(Form, A, primed) & is(Form, B, ready)
query legacy(p: Part) = count(p)
"""
        for i, (op, n) in enumerate([("==", 1), ("!=", 2), ("<", 2), ("<=", 1), (">", 0), (">=", 1)]):
            source += f"query raw{i} = count(p: Part where is(Form, p, raw)) {op} {n}\n"
        source += """query no_match = count(p: Part where count(p)) == 0
query beyond = count(p: Part where is(Form, p, ready)) > 4294967295
"""
        queries = check_queries(*compile_text(source), explain=True)["queries"]
        for i in range(6):
            row = queries[f"raw{i}"]
            self.assertEqual((row["verdict"], row["goalConditions"][0]["count"]), ("YES", 1))
        self.assertEqual(queries["legacy"]["targetBinding"], {"p": "A"})
        self.assertEqual((queries["no_match"]["verdict"], queries["beyond"]["verdict"]), ("NO", "NO"))
        empty = source.replace("fact count(A)\n", "")
        self.assertEqual(check_queries(*compile_text(empty))["queries"]["no_match"]["verdict"], "YES")

    def test_count_outer_variable_repeated_local_and_ground_history(self):
        source = """model Sites
entities Protein = A, B, C
static interacts(Protein, Protein)
fact interacts(A, A) & interacts(B, B) & interacts(C, A)
state Output of Protein = off, on
rule activate(p: Protein) when is(Output, p, off) -> set(Output, p, on)
query degree(p: Protein) = count(x: Protein where interacts(x, p)) == 2
query diagonal = count(x: Protein where interacts(x, x)) == 2
query paired(p: Protein) = count(x: Protein where interacts(x, p)) == 2 & occurs activate(p) >= 1
query blocked = paired without activate(A)
"""
        model, package, engine = compile_text(source)
        report = check_queries(model, package, engine, explain=True, binding_targets=["degree"])
        rows = report["queries"]
        self.assertEqual(rows["degree"]["bindingsAtEnd"]["matches"], [{"p": "A"}])
        self.assertEqual(rows["diagonal"]["goalConditions"][0]["count"], 2)
        self.assertEqual(rows["paired"]["events"][0]["binding"], ["A"])
        self.assertEqual(rows["blocked"]["verdict"], "NO")
        for row in (rows["paired"], rows["blocked"]):
            q, r = (bytes.fromhex(row[key]) for key in ("queryCbor", "resultCbor"))
            parse(q, 1, VERSION)
            verifier = replay_witness if row["verdict"] == "YES" else verify_closure
            verifier(package, q, r, bytes.fromhex(report["caseId"]))
        self.assertEqual(package, compile_text(source.split("query degree")[0])[1])

    def test_shorthand_invariant_and_ordinary_closure_match_in_tetrad(self):
        source = (EXAMPLES / "meiotic-crossover.mol").read_text()
        for expected, variant in [("PASS", source), ("FAIL", source.replace(" & set(Distal, p, B)", ""))]:
            compiled = compile_text(variant)
            rows = check_queries(*compiled, explain=True)["invariants"]
            self.assertEqual(rows["balanced"]["status"], expected)
            self.assertEqual(rows["no_three_b"]["status"], expected)
            if expected == "FAIL":
                violation = rows["balanced"]["violation"]
                self.assertEqual((len(violation["events"]), violation["goalConditions"][0]["count"]), (1, 1))

    def test_invalid_source_and_wire_and_replayed_witness(self):
        source = """model Parts
entities Part = A, B
entities Container = C
dynamic holds(Part, Container)
"""
        for line in [
            "query q(p: Part) = count(p: Part where holds(p, C)) == 1",
            "query q = count(p: Part where holds(A, C)) == 1",
            "query q = count(p: Container where holds(p, C)) == 1",
            "query q = count(p: Part where holds(p, C)) >= -1",
            "query q = count(p: Part where holds(p, C)) >= 4294967296",
            "rule q when count(p: Part where holds(p, C)) == 0 -> add holds(A, C)",
        ]:
            with self.subTest(line=line), self.assertRaises(ValueError):
                compile_text(source + line)
        compiled = compile_text(source + "query q = count(p: Part where holds(p, C)) >= 1")
        model, package, engine = compiled
        report = check_queries(*compiled)
        row = report["queries"]["q"]
        q = bytes.fromhex(row["queryCbor"])
        digest, nested = parse(q, 1)
        body = parse(nested, 1, VERSION)
        with self.assertRaisesRegex(ValueError, "MEMBER_QUERY_VERSION"):
            verify_query(package, pack(1, [digest, pack(1, body, 3)]))
        result = make_result(package, q, engine.start[0], [])
        with self.assertRaisesRegex(ValueError, "GOAL"):
            replay_witness(package, q, result, bytes.fromhex(report["caseId"]))
        body[2][1][0][2][0][2][1] = [2, 0]  # Container position cannot bind a Part.
        with self.assertRaisesRegex(ValueError, "MEMBER_TYPE"):
            verify_query(package, pack(1, [digest, pack(1, body, VERSION)]))
