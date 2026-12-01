"""Compare composed count witnesses with concrete shortest paths and their original verifier."""

import unittest

from author_verify import verify_certificate
from molish import check_queries
from test_author_properties import compile_text


class CountWitnessTests(unittest.TestCase):
    def shortest(self, source, distance):
        model, package, engine = compile_text(source)
        results = []
        for reference in (False, True):
            row = check_queries(model, package, engine, closure_only=reference)["queries"]["ready"]
            self.assertEqual(row["verdict"], "YES")
            self.assertEqual(len(row["events"]), distance)
            self.assertEqual(verify_certificate(package, bytes.fromhex(row["queryCbor"]),
                                                bytes.fromhex(row["resultCbor"]))[1], "YES")
            results.append(row)
        return results[0]

    def test_local_frontiers_choose_cheapest_distinct_members_under_intervention(self):
        row = self.shortest("""model Maturation
entities Cargo = A, B, C, D
state Phase of Cargo = precursor, middle, late, ready
initial is(Phase, C, late) & is(Phase, D, late)
rule first(c: Cargo) when is(Phase, c, precursor) -> set(Phase, c, middle)
rule second(c: Cargo) when is(Phase, c, middle) -> set(Phase, c, late)
rule final(c: Cargo) when is(Phase, c, late) -> set(Phase, c, ready)
query ready = count(c: Cargo where is(Phase, c, ready)) >= 2 without final(C)
""", 4)
        acted = [event["binding"][0] for event in row["events"]]
        self.assertEqual(acted.count("D"), 1)
        self.assertNotIn("C", acted)

    def test_reassign_contended_resource_with_target_in_second_argument(self):
        source = """model Assembly
entities Unit = A, B, C
entities Pool = X, Y, Z
dynamic active(Unit)
static fits(Pool, Unit)
fact fits(X, A) & fits(Y, A) & fits(X, B) & fits(Z, C)
dynamic slot(Pool, Unit) key(1) key(2)
rule place(p: Pool, u: Unit) when fits(p, u) & none slot(p, _) & none slot(_, u) -> add slot(p, u) & add active(u)
query ready = count(u: Unit where active(u)) == 3
"""
        row = self.shortest(source, 3)
        self.assertCountEqual([event["binding"] for event in row["events"]], [["Y", "A"], ["X", "B"], ["Z", "C"]])
        # A distinct rule can add two markers in a single step, invalidating
        # the one-marker-per-step lower bound even if the chosen path replays.
        self.shortest(source + "rule batch when not active(A) -> add active(A) & add active(B)\n", 2)

    def test_disjoint_bindings_can_still_share_a_guarded_global_state(self):
        source = """model GlobalSupply
entities Unit = A, B
entities Pool = X, Y
entities Controller = Token
state Supply of Token = armed, empty
dynamic active(Unit)
static fits(Unit, Pool)
fact fits(A, X) & fits(B, Y)
rule place(u: Unit, p: Pool) when fits(u, p) & is(Supply, armed) -> add active(u) & set(Supply, empty)
rule reset when is(Supply, empty) -> set(Supply, armed)
query ready = count(u: Unit where active(u)) >= 2
"""
        row = self.shortest(source, 3)
        self.assertEqual([e["rule"] for e in row["events"]], ["place", "reset", "place"])
        model, package, engine = compile_text(source)
        limited = check_queries(model, package, engine, max_checks=5)["queries"]["ready"]
        self.assertEqual(limited["verdict"], "UNKNOWN")
        self.assertEqual(limited["stats"]["checks"], 5)
