"""Population bounds must follow from the original query, initial state and intervention."""

import unittest
from copy import deepcopy

from author_verify import verify_certificate
from finite import cbor
from molir import dg, pack, parse
from molish import check_queries
from solver import bounded
from test_author_properties import compile_text


def carriers(n):
    members = ", ".join(f"C{i}" for i in range(1, n + 1))
    return f"""model Carriers
entities Carrier = {members}
state Phase of Carrier = empty, loaded, delivered
rule load(c: Carrier) when is(Phase, c, empty) -> set(Phase, c, loaded)
rule unload(c: Carrier) when is(Phase, c, loaded) -> set(Phase, c, empty)
rule deliver(c: Carrier) when is(Phase, c, loaded) -> set(Phase, c, delivered)
rule recover(c: Carrier) when is(Phase, c, delivered) -> set(Phase, c, loaded)
"""


COUNT = "count(c: Carrier where is(Phase, c, delivered))"


def binary(row):
    return bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])


class CountBoundTests(unittest.TestCase):
    def check_result(self, package, row, expected):
        self.assertEqual(row["verdict"], expected)
        self.assertEqual(verify_certificate(package, *binary(row))[1], expected)

    def test_reversible_carriers_in_round_four(self):
        for n in (8, 16, 32):
            with self.subTest(size=n):
                compiled = compile_text(carriers(n) + f"query all_blocked = {COUNT} == {n} without deliver(C{n})")
                row = check_queries(*compiled)["queries"]["all_blocked"]
                self.check_result(compiled[1], row, "NO")
                self.assertEqual(row["stats"]["states"], 1)
                detail = row["countBound"]
                self.assertEqual((detail["populationSize"], detail["upperBound"]), (n, n - 1))
                self.assertEqual([entry["member"] for entry in detail["excludedMembers"]], [f"C{n}"])

    def test_two_exclusions_and_exact_boundary(self):
        bans = " without deliver(C1), deliver(C2)"
        compiled = compile_text(carriers(8) + "\n".join(f"query {name} = {COUNT} {op} {limit}{bans}"
            for name, op, limit in (("equal", "==", 7), ("lower", ">=", 7), ("strict", ">", 6),
                                    ("possible", "==", 6), ("below", "<", 7), ("different", "!=", 7))))
        rows = check_queries(*compiled)["queries"]
        for name in ("equal", "lower", "strict"):
            self.check_result(compiled[1], rows[name], "NO")
            self.assertEqual(rows[name]["stats"]["states"], 1)
        for name in ("possible", "below", "different"):
            self.check_result(compiled[1], rows[name], "YES")
        delivered = [e["binding"][0] for e in rows["possible"]["events"] if e["rule"] == "deliver"]
        self.assertEqual(set(delivered), {f"C{i}" for i in range(3, 9)})

    def test_initially_satisfied_member_cannot_be_excluded(self):
        compiled = compile_text(carriers(4) + f"""
initial case default
initial case is(Phase, C4, delivered)
query any all_blocked = {COUNT} >= 4 without deliver(C4)
""")
        row = check_queries(*compiled, all_initials=True)["queries"]["all_blocked"]
        self.check_result(compiled[1], row, "YES")
        cases = {case["frames"][0]["states"]["Phase(C4)"]: case["verdict"] for case in row["cases"]}
        self.assertEqual(cases, {"empty": "NO", "delivered": "YES"})

    def test_outer_parameter_cannot_be_fixed_to_an_unsuitable_target(self):
        compiled = compile_text("""model Docks
entities Carrier = A, B, C
entities Dock = X, Y
static accepts(Carrier, Dock)
state Mark of Carrier = off, on
rule mark(c: Carrier) when is(Mark, c, off) -> set(Mark, c, on)
fact accepts(A, Y) & accepts(B, Y) & accepts(C, Y)
query ground = count(c: Carrier where accepts(c, X)) >= 3
query variable(d: Dock) = count(c: Carrier where accepts(c, d)) >= 3
""")
        rows = check_queries(*compiled)["queries"]
        self.check_result(compiled[1], rows["ground"], "NO")
        self.check_result(compiled[1], rows["variable"], "YES")
        self.assertEqual(rows["variable"]["targetBinding"], {"d": "Y"})
        variable, _ = binary(rows["variable"])
        _, original = binary(rows["ground"])
        forged = parse(original, 2)
        self.assertEqual(forged[5][0][1], 7)
        forged[1] = dg(variable)
        with self.assertRaises(ValueError):
            verify_certificate(compiled[1], variable, pack(2, forged))

    def test_member_only_conjunct_suffices_for_all_outer_bindings(self):
        model, package, engine = compile_text("""model Docks
entities Carrier = A, B, C
entities Dock = X, Y
static accepts(Carrier, Dock)
static ready(Carrier)
state Mark of Carrier = off, on
rule mark(c: Carrier) when is(Mark, c, off) -> set(Mark, c, on)
fact ready(A) & ready(B) & accepts(A, Y) & accepts(B, Y) & accepts(C, Y)
query dock(d: Dock) = count(c: Carrier where accepts(c, d)) == 3
query ready_only = count(c: Carrier where ready(c)) == 3
""")
        rows = check_queries(model, package, engine)["queries"]
        self.assertEqual(parse(binary(rows["ready_only"])[1], 2)[5][0][1], 7)
        qbody = parse(binary(rows["dock"])[0], 1)
        target = qbody[2]
        # A MolIR member predicate is a conjunction. Only the ready(c)
        # conjunct is groundable before choosing an outer dock binding.
        ready = model.queries["ready_only"][0][1][0][2]
        target[1][0][2] = sorted(target[1][0][2] + ready)
        query = pack(1, qbody)
        decision = bounded(engine, 0, target, qbody[4], compact=True)
        self.assertEqual(decision[3][0][1], 7)
        result = pack(2, [dg(package), dg(query), *decision])
        self.assertEqual(verify_certificate(package, query, result)[1], "NO")

    def test_verifier_rechecks_distinct_members_intervention_and_threshold(self):
        compiled = compile_text(carriers(4) + f"""
query blocked = {COUNT} >= 3 without deliver(C1), deliver(C2)
query allowed = {COUNT} >= 3 without deliver(C1)
query weaker = {COUNT} >= 2 without deliver(C1), deliver(C2)
""")
        model, package, _ = compiled
        rows = check_queries(*compiled)["queries"]
        self.check_result(package, rows["blocked"], "NO")
        query, result = binary(rows["blocked"])
        body = parse(result, 2)
        _, kind, (guard, members) = body[5][0]
        self.assertEqual(kind, 7)
        first, second = members
        self.assertEqual({first[0], second[0]}, {model.entities[n][0] for n in ("C1", "C2")})
        wrong_member = [model.entities["C3"][0], *first[1:]]
        for payload in ([guard, [first, first]], [guard, [first]], [guard, [wrong_member, second]],
                        [guard, [[first[0], 1], second]], [guard + 1, members]):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                forged = deepcopy(body)
                forged[5][0][2] = payload
                verify_certificate(package, query, pack(2, forged))
        for name in ("allowed", "weaker"):
            self.check_result(package, rows[name], "YES")
            other, _ = binary(rows[name])
            forged = deepcopy(body)
            forged[1] = dg(other)
            with self.subTest(query=name), self.assertRaises(ValueError):
                verify_certificate(package, other, pack(2, forged))

    def test_exclusion_chain_and_alternative_route(self):
        source = carriers(4).split("rule recover")[0] + f"query missing = {COUNT} == 4 without load(C1)"
        compiled = compile_text(source)
        row = check_queries(*compiled)["queries"]["missing"]
        self.check_result(compiled[1], row, "NO")
        query, result = binary(row)
        body = parse(result, 2)
        case, = body[5]
        self.assertEqual(case[1], 7)
        member, = case[2][1]
        self.assertGreater(len(member), 2)
        del member[2:]
        with self.assertRaises(ValueError):
            verify_certificate(compiled[1], query, pack(2, body))

        alternative = compile_text(source + """
rule direct(c: Carrier) when is(Phase, c, empty) -> set(Phase, c, delivered)
""")
        answer = check_queries(*alternative)["queries"]["missing"]
        self.check_result(alternative[1], answer, "YES")
        new_query, _ = binary(answer)
        forged = parse(result, 2)
        forged[:2] = [dg(alternative[1]), dg(new_query)]
        with self.assertRaises(ValueError):
            verify_certificate(alternative[1], new_query, pack(2, forged))

    def test_budget_and_domain_cardinality(self):
        compiled = compile_text(carriers(4) + f"""
query bound = {COUNT} > 2 without deliver(C1), deliver(C2)
query beyond = {COUNT} > 4
""")
        model, package, engine = compiled
        rows = check_queries(*compiled)["queries"]
        self.check_result(package, rows["beyond"], "NO")
        self.assertEqual(parse(binary(rows["beyond"])[1], 2)[5][0][2], [0, []])
        self.assertEqual(rows["beyond"]["stats"]["checks"], 1)
        row = rows["bound"]
        self.check_result(package, row, "NO")
        self.assertEqual(row["stats"]["checks"], 3)
        query, result = binary(row)
        target, bans = model.queries["bound"]
        case_bytes = len(cbor(parse(result, 2)[5][0]))
        for checks, cap in ((2, case_bytes), (3, case_bytes - 1)):
            with self.subTest(checks=checks, cap=cap):
                decision = bounded(engine, 0, target, [1, 1, checks, cap], model.forbidden(bans), compact=True)
                self.assertEqual(decision[0], 2)
                body = parse(result, 2)
                query_body = parse(query, 1)
                query_body[4] = [1, 1, checks, cap]
                limited = pack(1, query_body)
                body[1] = dg(limited)
                with self.assertRaises(ValueError):
                    verify_certificate(package, limited, pack(2, body))

    def test_checks_budget_is_shared_across_initial_states(self):
        compiled = compile_text(carriers(4) + f"""
initial case default
initial case is(Phase, C1, loaded)
query any all_blocked = {COUNT} == 4 without deliver(C4)
""")
        row = check_queries(*compiled, all_initials=True)["queries"]["all_blocked"]
        self.check_result(compiled[1], row, "NO")
        self.assertEqual(row["stats"]["checks"], 4)
        query, result = binary(row)
        qbody = parse(query, 1)
        qbody[4][2] = 3
        limited = pack(1, qbody)
        forged = parse(result, 2)
        forged[1] = dg(limited)
        with self.assertRaises(ValueError):
            verify_certificate(compiled[1], limited, pack(2, forged))

    def test_all_rules_disabled_prefers_smaller_closure_if_it_fits(self):
        compiled = compile_text("""model Markers
entities Carrier = A, B, C, D
state Mark of Carrier = off, on
rule mark(c: Carrier) when is(Mark, c, off) -> set(Mark, c, on)
query one = count(c: Carrier where is(Mark, c, on)) >= 1 without mark
query beyond = count(c: Carrier where is(Mark, c, on)) > 4 without mark
""")
        regular = check_queries(*compiled)["queries"]["one"]
        reference = check_queries(*compiled, closure_only=True)["queries"]["one"]
        self.check_result(compiled[1], regular, "NO")
        self.assertEqual(binary(regular), binary(reference))
        self.assertEqual(regular["closureSize"], 1)

        tight = check_queries(*compiled, max_checks=1)["queries"]["beyond"]
        self.check_result(compiled[1], tight, "NO")
        self.assertEqual(parse(binary(tight)[1], 2)[5][0][1:], [7, [0, []]])
        self.assertEqual(tight["stats"]["checks"], 1)
        reference = check_queries(*compiled, closure_only=True, max_checks=1)["queries"]["beyond"]
        self.assertEqual(reference["verdict"], "UNKNOWN")

    def test_default_field_value_requires_each_nondefault_marker_to_be_absent(self):
        source = """model FixedPhase
entities Carrier = A, B
state Phase of Carrier = empty, loaded, delivered
initial is(Phase, B, delivered)
rule reset(c: Carrier) when is(Phase, c, delivered) -> set(Phase, c, empty)
query all_empty = count(c: Carrier where is(Phase, c, empty)) == 2 without reset(B)
"""
        compiled = compile_text(source)
        row = check_queries(*compiled)["queries"]["all_empty"]
        self.check_result(compiled[1], row, "NO")
        detail = row["countBound"]
        self.assertEqual(detail["upperBound"], 1)
        member, = detail["excludedMembers"]
        self.assertEqual(member["member"], "B")
        self.assertEqual(member["steps"][-1]["condition"], "not is(Phase, B, delivered)")
        changed = compile_text(source + "rule backup(c: Carrier) when is(Phase, c, delivered) -> set(Phase, c, empty)")
        answer = check_queries(*changed)["queries"]["all_empty"]
        self.check_result(changed[1], answer, "YES")
        self.assertEqual([(event["rule"], event["binding"]) for event in answer["events"]], [("backup", ["B"])])
