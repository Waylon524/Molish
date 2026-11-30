import unittest

from author_symbols import read_symbols
from molish import check_queries
from molish04 import assemble, dg, parse, verify_query
from test_author_properties import EXAMPLES, compile_text


def example(name):
    return (EXAMPLES / (name + ".mol")).read_text()


class AuthorMechanisms(unittest.TestCase):
    def test_ground_intervention_and_negative_relation(self):
        source = example("receptor-ligand")
        model, package, engine = compile_text(source)
        rows = check_queries(model, package, engine)["queries"]
        self.assertEqual(rows["unlisted_present"]["targetBinding"], {"r": "R2", "l": "L1"})
        self.assertEqual(rows["block_pair"]["closureSize"], 1)
        query = bytes.fromhex(rows["block_pair"]["queryCbor"])
        self.assertEqual(verify_query(package, query)[3], [[3, 1, [1, 3]]])
        other = source + "\ninitial is(Availability, L2, present)\nquery block_all = is(Activity, R1, active) without activate"
        rows = check_queries(*compile_text(other))["queries"]
        self.assertEqual(rows["block_pair"]["events"][0]["binding"], ["R1", "L2"])
        self.assertEqual(rows["block_all"]["verdict"], "NO")
        for suffix in ("without activate(R1)", "without activate(L1, R1)", "without activate(x, L1)"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                compile_text(source + "\nquery bad = is(Activity, R1, active) " + suffix)

    def test_specialized_rule_intervention(self):
        source = example("kinesin") + """
query first = bound(HeadA, S2) without land(HeadB, HeadA, S2, S3)
query second = bound(HeadB, S3) without land(HeadB, HeadA, S2, S3)
query none = bound(HeadA, S2) without land(HeadA, HeadB, S1, S2), land(HeadB, HeadA, S2, S3)
"""
        m, p, e = compile_text(source)
        rows = check_queries(m, p, e, contact_views=["first"])["queries"]
        self.assertEqual(rows["first"]["events"][-1]["binding"], ["HeadA", "HeadB", "S1", "S2"])
        self.assertEqual(rows["first"]["projection"]["verdict"], "YES")
        self.assertEqual([rows[n]["verdict"] for n in ("second", "none")], ["NO", "NO"])
        forbid, = verify_query(p, bytes.fromhex(rows["first"]["queryCbor"]))[3]
        op, rid, binding = forbid
        self.assertEqual(op, 3)
        self.assertEqual(e.args(m.compiled_rules[rid][1], binding),
                         tuple(m.entities[n][0] for n in ("HeadB", "HeadA", "S2", "S3")))

    def test_dynamic_keys_provenance_and_content_lock(self):
        source = example("reversible-assembly")
        m, p, e = compile_text(source)
        report = check_queries(m, p, e)
        path = report["queries"]["transfer"]
        self.assertEqual([event["rule"] for event in path["events"]], ["release", "recruit"])
        self.assertEqual([frame["relations"]["member"] for frame in path["frames"]],
                         [[["Alpha", "C1"]], [], [["Alpha", "C2"]]])
        self.assertEqual(report["invariants"]["unique_complex"]["status"], "PASS")
        self.assertEqual(report["queries"]["held"]["verdict"], "NO")
        self.assertEqual([c["stance"] for c in report["claims"]], ["supports", "opposes", "supports"])
        self.assertEqual(report["claims"][0]["target"], report["claims"][1]["target"])
        release = report["claims"][2]["target"]["wireId"]
        self.assertGreater(len(e.applicable_evidence(e.start[0], release)), 1)
        unlocked = source + "\nclaim Notes observation supports fact compatible(Beta, C2)\nquery missing = not compatible(Beta, C2)"
        locked = unlocked.replace('urn:molish:example:notes"', 'urn:molish:example:notes#v1" sha256 ' + dg(b"fixture").hex())
        m, pkg, e = compile_text(locked)
        self.assertNotEqual(p, pkg)
        self.assertEqual(read_symbols(pkg), read_symbols(p))
        assemble(pkg, {}, {2: b"fixture"})
        with self.assertRaisesRegex(ValueError, "SOURCE_DIGEST"):
            assemble(pkg, {}, {2: b"other"})
        self.assertEqual(check_queries(m, pkg, e)["queries"]["missing"]["verdict"], "YES")
        no_key = check_queries(*compile_text(source.replace(" key(1)", "").replace(
            "none member(s, _)", "not member(s, C1) & not member(s, C2)")))
        self.assertEqual(no_key["invariants"]["unique_complex"]["status"], "FAIL")
        for extra in ("initial member(Alpha, C2)", "initial member(C2, Alpha)",
                      "rule bad when member(Alpha, C1) -> remove compatible(Alpha, C1)",
                      "claim Missing observation supports rule recruit"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                compile_text(source + "\n" + extra)

    def test_counters_initial_quantifiers_and_partial_proofs(self):
        source = example("resource-pool")
        m, p, e = compile_text(source)
        self.assertEqual(compile_text(source + "\ninitial case Free = 1 & Incorporated = 1")[1], p)
        rows = check_queries(m, p, e)
        self.assertEqual(len(rows["initialCases"]), 2)
        self.assertEqual(rows["invariants"]["conserved"]["status"], "PASS")
        self.assertEqual([c["verdict"] for c in rows["queries"]["full_somewhere"]["cases"]], ["NO", "YES"])
        self.assertEqual(rows["queries"]["full_everywhere"]["verdict"], "NO")
        complete = rows["queries"]["complete"]
        self.assertTrue(complete["allInitialsProved"])
        self.assertEqual([len(case["events"]) for case in complete["cases"]], [1, 2])
        for case in complete["cases"]:
            for frame in case["frames"]:
                counts = frame["counts"]
                self.assertEqual(counts["Free"] + counts["Incorporated"], 2)
                self.assertEqual(counts["Cost"], 1)
        limited = check_queries(m, p, e, max_initials=1)
        self.assertEqual(limited["queries"]["complete"]["verdict"], "UNKNOWN")
        self.assertEqual(limited["queries"]["complete"]["cases"][0]["verdict"], "YES")
        self.assertEqual(limited["invariants"]["conserved"]["status"], "UNKNOWN")
        mutant = source.replace("decrease Free by Cost & ", "")
        violation = check_queries(*compile_text(mutant))["invariants"]["conserved"]
        self.assertEqual(violation["status"], "FAIL")
        self.assertEqual(len(violation["violation"]["events"]), 1)
        for change in (source.replace("Cost of Pool unit molecule", "Cost of Pool unit charge"),
                       source + "\ninitial Free = 3", source.replace("decrease Free by Cost", "decrease Cost by 1")):
            with self.assertRaises(ValueError):
                compile_text(change)

    def test_projection_with_multiple_starts_counts_and_evidence(self):
        source = """model Cases
use occupancy
actors Actor = A, B
sites Site = S
counter Fuel of A unit token max 1
initial case bound(A, S) & Fuel = 1
initial case bound(B, S) & Fuel = 1
rule leave(p: Actor) = release(p, S) when Fuel >= 1 also decrease Fuel by 1
source Demo = human "author" "run" "1" "urn:fixture"
claim Demo observation supports rule leave
query each released = vacant(S) & not bound(A, S) & Fuel == 0
"""
        row = check_queries(*compile_text(source), contact_views=["released"])["queries"]["released"]
        self.assertEqual(len(row["cases"]), 2)
        for case in row["cases"]:
            view = case["projection"]
            self.assertEqual(view["events"][0]["binding"], case["events"][0]["binding"])
            self.assertEqual(view["goal"]["omitted"], ["Fuel == 0"])
            self.assertNotIn("counts", view["frames"][0])
            core = parse(parse(bytes.fromhex(view["modelCbor"]), 0)[0], 0, 3)
            self.assertEqual(core[3], [])
            self.assertEqual(len(core[7][1]), 1)
