"""Structural capacity must bind a counted member to a distinct resource in every reachable state."""

import unittest

from author_verify import verify_certificate
from finite import cbor
from molir import dg, pack, parse
from molish import check_queries
from solver import bounded
from test_author_properties import compile_text


MODEL = """model Allocation
entities Client = A, B, C, D
entities Token = X, Y
state Use of Client = idle, active
dynamic lease(Client, Token) key(1) key(2)
rule take(c: Client, t: Token) when none lease(c, _) & none lease(_, t) -> add lease(c, t) & set(Use, c, active)
rule give(c: Client, t: Token) when lease(c, t) -> remove lease(c, t) & set(Use, c, idle)
"""
COUNT = "count(c: Client where is(Use, c, active))"
THREE = f"query three = {COUNT} >= 3\n"


def wire(row):
    return bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])


def claimed_no(package, query, start, proof):
    return pack(2, [dg(package), dg(query), 1, 1, 0, [[start, 8, proof]]])


class CapacityBoundTests(unittest.TestCase):
    def checked(self, row, package, expected):
        self.assertEqual(row["verdict"], expected)
        query, result = wire(row)
        self.assertEqual(verify_certificate(package, query, result)[1], expected)
        return parse(result, 2)[5]

    def test_both_endpoint_orders_and_only_resource_key_needed(self):
        reversed_model = (MODEL.replace("lease(Client, Token)", "lease(Token, Client)")
                          .replace("lease(c, t)", "lease(t, c)")
                          .replace("none lease(c, _) & none lease(_, t)", "none lease(_, c) & none lease(t, _)"))
        resource_key_only = MODEL.replace(" key(1)", "").replace("none lease(c, _) & ", "")
        for source, member_end in ((MODEL, 0), (reversed_model, 1), (resource_key_only, 0)):
            with self.subTest(member_end=member_end, source=source):
                compiled = compile_text(source + THREE + f"query enough = {COUNT} == 2\n")
                model, package, _ = compiled
                rows = check_queries(*compiled)["queries"]
                case, = self.checked(rows["three"], package, "NO")
                self.assertEqual(case[1:], [8, [0, 0, model.relations["lease"][0], member_end]])
                self.assertEqual(rows["three"]["stats"]["states"], 1)
                self.checked(rows["enough"], package, "YES")
                reference = check_queries(*compiled, closure_only=True)["queries"]["three"]
                closure, = self.checked(reference, package, "NO")
                self.assertEqual(closure[1], 1)

    def test_inductive_updates_may_mark_a_held_token_and_swap_it(self):
        source = (MODEL.replace("add lease(c, t) & set(Use, c, active)", "add lease(c, t)") +
                  """rule activate(c: Client, t: Token) when lease(c, t) -> set(Use, c, active)
rule swap(c: Client, t: Token, u: Token) when lease(c, t) & none lease(_, u) -> remove lease(c, t) & add lease(c, u)
""")
        compiled = compile_text(source + THREE + f"query two = {COUNT} == 2\n")
        rows = check_queries(*compiled)["queries"]
        case, = self.checked(rows["three"], compiled[1], "NO")
        self.assertEqual(case[1], 8)
        self.checked(rows["two"], compiled[1], "YES")

    def test_breaking_a_premise_releases_a_real_third_client(self):
        variants = {
            "third token": MODEL.replace("Token = X, Y", "Token = X, Y, Z"),
            "resource shared": MODEL.replace(" key(2)", "").replace(" & none lease(_, t)", ""),
            "mark without token": MODEL + "rule bypass(c: Client) when is(Use, c, idle) -> set(Use, c, active)\n",
            "release without clearing": MODEL.replace(" & set(Use, c, idle)", ""),
            "mark a different client": MODEL + (
                "rule leak(c: Client, d: Client, t: Token) when lease(c, t) -> add lease(c, t) & set(Use, d, active)\n"),
            "clear a different client": MODEL.replace("rule give(c: Client, t: Token)",
                "rule give(c: Client, t: Token, d: Client)").replace("set(Use, c, idle)", "set(Use, d, idle)"),
            "delete the supporting guard": MODEL + (
                "rule borrow(c: Client, t: Token) when lease(c, t) -> remove lease(c, t) & set(Use, c, active)\n"),
            "initial orphan": MODEL + "initial is(Use, A, active)\n",
        }
        for reason, source in variants.items():
            with self.subTest(reason=reason):
                model, package, engine = compile_text(source + THREE)
                row = check_queries(model, package, engine)["queries"]["three"]
                self.checked(row, package, "YES")
                # Bind both digests, initial state and relation ID to the mutant.
                # Reject the argument for its logic, even with valid metadata.
                query, _ = wire(row)
                proof = [0, 0, model.relations["lease"][0], 0]
                with self.assertRaises(ValueError):
                    verify_certificate(package, query, claimed_no(package, query, engine.start[0], proof))

    def test_support_checked_for_each_initial_state(self):
        source = MODEL + f"""initial case lease(A, X) & is(Use, A, active)
initial case is(Use, A, active)
query any three = {COUNT} >= 3
"""
        compiled = compile_text(source)
        row = check_queries(*compiled, all_initials=True)["queries"]["three"]
        cases = self.checked(row, compiled[1], "YES")
        self.assertCountEqual([case[1] for case in cases], [0, 8])
        self.assertCountEqual([case["verdict"] for case in row["cases"]], ["YES", "NO"])

    def test_threshold_polarity_and_unrelated_conditions(self):
        source = (MODEL + """static ready(Client, Token)
static baseline(Client)
fact baseline(A) & baseline(B) & baseline(C)
fact ready(A, X) & ready(B, X) & ready(C, X)
query outsiders(t: Token) = count(c: Client where ready(c, t)) >= 3
query fixed = count(c: Client where baseline(c)) >= 3
""" + "\n".join(f"query {name} = {COUNT} {condition}" for name, condition in
                          (("equal", "== 3"), ("strict", "> 2"), ("enough", ">= 2"),
                           ("below", "< 3"), ("different", "!= 3"))) +
                  "\nquery idle = count(c: Client where is(Use, c, idle)) >= 3\n")
        model, package, engine = compile_text(source)
        rows = check_queries(model, package, engine)["queries"]
        for name in ("equal", "strict"):
            case, = self.checked(rows[name], package, "NO")
            self.assertEqual(case[1], 8)
        for name in ("enough", "below", "different", "idle", "outsiders", "fixed"):
            with self.subTest(name=name):
                self.checked(rows[name], package, "YES")
                query, _ = wire(rows[name])
                forged = claimed_no(package, query, engine.start[0], [0, 0, model.relations["lease"][0], 0])
                with self.assertRaises(ValueError):
                    verify_certificate(package, query, forged)

        # Only one necessary conjunct needs a population bound. An additional
        # predicate with an outer variable restricts the same member set further.
        body = parse(wire(rows["outsiders"])[0], 1)
        guard = body[2][1][0]
        marker = parse(wire(rows["equal"])[0], 1)[2][1][0][2][0]
        guard[2] = sorted([*guard[2], marker])
        query = pack(1, body)
        answer = bounded(engine, 0, body[2], body[4], compact=True)
        case, = answer[3]
        self.assertEqual(case[1:], [8, [0, guard[2].index(marker), model.relations["lease"][0], 0]])
        self.assertEqual(verify_certificate(package, query, pack(2, [dg(package), dg(query), *answer]))[1], "NO")

    def test_tamper_coordinates_bound_and_budgets(self):
        model, package, engine = compile_text(MODEL + THREE)
        row = check_queries(model, package, engine)["queries"]["three"]
        query, result = wire(row)
        case, = self.checked(row, package, "NO")
        start, kind, proof = case
        self.assertEqual(kind, 8)
        g, p, relation, end = proof
        for invalid in ([g+1,p,relation,end], [g,p+1,relation,end], [g,p,relation,1-end],
                        [g,p,model.fields["Use"].relations[0],end], [*proof,1], proof[:-1]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                verify_certificate(package, query, claimed_no(package, query, start, invalid))
        cost = 2 + len(engine.rules)
        self.assertEqual(row["stats"]["checks"], cost)
        size = len(cbor(case))
        for checks, nbytes, expected in ((cost,size,"NO"), (cost-1,size,"UNKNOWN"), (cost,size-1,"UNKNOWN")):
            with self.subTest(checks=checks, nbytes=nbytes):
                body = parse(query, 1)
                body[4] = [1, 1, checks, nbytes]
                limited = pack(1, body)
                answer = bounded(engine, 0, body[2], body[4], compact=True)
                result = pack(2, [dg(package), dg(limited), *answer])
                self.assertEqual(verify_certificate(package, limited, result)[1], expected)
                if expected == "UNKNOWN":
                    with self.assertRaises(ValueError):
                        verify_certificate(package, limited, claimed_no(package, limited, start, proof))

    def test_check_budget_is_shared_across_capacity_proofs(self):
        source = MODEL + f"""initial case default
initial case lease(A, X) & is(Use, A, active)
query any three = {COUNT} >= 3
"""
        compiled = compile_text(source)
        row = check_queries(*compiled, all_initials=True)["queries"]["three"]
        cases = self.checked(row, compiled[1], "NO")
        self.assertEqual([c[1] for c in cases], [8, 8])
        query, result = wire(row)
        body = parse(query, 1)
        body[4][2] = row["stats"]["checks"] - 1
        limited = pack(1, body)
        forged = parse(result, 2)
        forged[1] = dg(limited)
        with self.assertRaises(ValueError):
            verify_certificate(compiled[1], limited, pack(2, forged))
