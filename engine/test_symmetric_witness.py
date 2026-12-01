"""Verify concrete witnesses for population queries against their original model and bans."""

import unittest

from author_verify import verify_certificate
from molir import pack, parse
from molish import check_queries
from test_author_properties import compile_text


PROCESS = "rule process(p: Protein) when is(Form, p, raw) -> set(Form, p, done)\n"


def population(size):
    members = ", ".join(f"P{i}" for i in range(1, size + 1))
    return f"""model Processing
entities Protein = {members}
state Form of Protein = raw, done
"""


class SymmetricWitnessTests(unittest.TestCase):
    def test_count_witnesses_replay_as_distinct_original_bindings(self):
        for size in (16, 32):
            last = f"P{size}"
            count = "count(x: Protein where is(Form, x, done))"
            model, package, engine = compile_text(population(size) + PROCESS + f"""
query half = {count} >= {size // 2}
query all_done = {count} == {size}
query half_without_last = {count} >= {size // 2} without process({last})
""")
            queries = check_queries(model, package, engine)["queries"]
            for name, length in (("half", size // 2), ("all_done", size), ("half_without_last", size // 2)):
                with self.subTest(size=size, query=name):
                    row = queries[name]
                    self.assertEqual(row["verdict"], "YES")
                    query = bytes.fromhex(row["queryCbor"])
                    result = bytes.fromhex(row["resultCbor"])
                    self.assertEqual(verify_certificate(package, query, result)[1], "YES")
                    bindings = []
                    for event in row["events"]:
                        self.assertEqual(event["rule"], "process")
                        member, = event["binding"]
                        self.assertIn(member, model.groups["Protein"][2])
                        bindings.append(member)
                    self.assertEqual(len(bindings), length)
                    self.assertEqual(len(set(bindings)), length)
                    if name == "half_without_last":
                        self.assertNotIn(last, bindings)
                        # Substitute a valid local event and its matching delta. Only the
                        # query's named intervention makes this alternative path invalid.
                        body = parse(result, 2)
                        case, = body[5]
                        events, _ = case[2]
                        rid = events[-1][0]
                        forbidden_binding = [model.entities[last][0]]
                        _, delta = engine.step(engine.start[0], rid, forbidden_binding)
                        events[-1] = [rid, forbidden_binding, delta]
                        with self.assertRaises(ValueError):
                            verify_certificate(package, query, pack(2, body))

    def test_shared_resource_prevents_independent_processing(self):
        source = population(16) + """
entities Resource = Token
state Supply of Token = ready, spent
rule process(p: Protein) when is(Form, p, raw) & is(Supply, ready) -> set(Form, p, done) & set(Supply, spent)
query one = count(x: Protein where is(Form, x, done)) >= 1
query two = count(x: Protein where is(Form, x, done)) >= 2
"""
        model, package, engine = compile_text(source)
        rows = check_queries(model, package, engine)["queries"]
        for name, expected in (("one", "YES"), ("two", "NO")):
            row = rows[name]
            self.assertEqual(row["verdict"], expected)
            self.assertEqual(verify_certificate(package, bytes.fromhex(row["queryCbor"]),
                                                bytes.fromhex(row["resultCbor"]))[1], expected)

    def test_two_reversible_stages_preserve_each_carriers_history(self):
        moves = {"load": ("empty", "loaded"), "unload": ("loaded", "empty"),
                 "deliver": ("loaded", "delivered"), "recover": ("delivered", "loaded")}
        for size in (8, 16):
            with self.subTest(size=size):
                carriers = [f"C{i}" for i in range(size)]
                source = f"""model CargoTransport
entities Carrier = {", ".join(carriers)}
state Cargo of Carrier = empty, loaded, delivered
rule load(c: Carrier) when is(Cargo, c, empty) -> set(Cargo, c, loaded)
rule unload(c: Carrier) when is(Cargo, c, loaded) -> set(Cargo, c, empty)
rule deliver(c: Carrier) when is(Cargo, c, loaded) -> set(Cargo, c, delivered)
rule recover(c: Carrier) when is(Cargo, c, delivered) -> set(Cargo, c, loaded)
query finished = count(c: Carrier where is(Cargo, c, delivered)) == {size}
"""
                model, package, engine = compile_text(source)
                row = check_queries(model, package, engine)["queries"]["finished"]
                self.assertEqual(row["verdict"], "YES")
                self.assertEqual(verify_certificate(package, bytes.fromhex(row["queryCbor"]),
                                                    bytes.fromhex(row["resultCbor"]))[1], "YES")
                phases = dict.fromkeys(carriers, "empty")
                for event in row["events"]:
                    name, = event["binding"]
                    before, after = moves[event["rule"]]
                    self.assertEqual(phases[name], before)
                    phases[name] = after
                self.assertEqual(set(phases.values()), {"delivered"})

    def test_eligibility_and_initial_state_distinguish_members(self):
        source = """model Carriers
entities Carrier = A, B, C, D, E, F, G, H, I, J, K, L, M, N, O, P
state Phase of Carrier = waiting, done
static licensed(Carrier)
fact licensed(A) & licensed(C)
initial case is(Phase, D, waiting)
initial case is(Phase, D, done)
rule load(c: Carrier) when licensed(c) & is(Phase, c, waiting) -> set(Phase, c, done)
query any three = count(c: Carrier where is(Phase, c, done)) == 3
"""
        model, package, engine = compile_text(source)
        row = check_queries(model, package, engine, all_initials=True)["queries"]["three"]
        self.assertEqual(verify_certificate(package, bytes.fromhex(row["queryCbor"]),
                                            bytes.fromhex(row["resultCbor"]))[1], "YES")
        cases = {case["frames"][0]["states"]["Phase(D)"]: case for case in row["cases"]}
        self.assertEqual(cases["waiting"]["verdict"], "NO")
        self.assertEqual(cases["done"]["verdict"], "YES")
        self.assertCountEqual([e["binding"] for e in cases["done"]["events"]], [["A"], ["C"]])

    def test_negative_requires_a_concrete_closed_set(self):
        compiled = compile_text(population(16) + """
static eligible(Protein)
fact eligible(P1) & eligible(P2) & eligible(P3) & eligible(P4) & eligible(P5) & eligible(P6)
rule process(p: Protein) when eligible(p) & is(Form, p, raw) -> set(Form, p, done)
query crowded = count(p: Protein where is(Form, p, done)) >= 2 & count(p: Protein where is(Form, p, raw)) >= 15
""")
        _, package, _ = compiled
        row = check_queries(*compiled)["queries"]["crowded"]
        self.assertEqual(row["verdict"], "NO")
        self.assertEqual(row["closureSize"], 64)
        query = bytes.fromhex(row["queryCbor"])
        result = bytes.fromhex(row["resultCbor"])
        self.assertEqual(verify_certificate(package, query, result)[1], "NO")

        # The six eligible members yield exactly 64 reachable concrete states.
        # Keeping one representative for each of seven counts loses successors.
        body = parse(result, 2)
        case, = body[5]
        representatives = {}
        for state in case[2]:
            representatives.setdefault(len(state[1]), state)
        self.assertEqual(len(representatives), 7)
        case[2] = list(representatives.values())
        with self.assertRaises(ValueError):
            verify_certificate(package, query, pack(2, body))

    def test_concrete_closure_fits_the_same_check_budget_after_pruning(self):
        compiled = compile_text(population(16) + """
static eligible(Protein)
fact eligible(P1) & eligible(P2)
rule process(p: Protein) when eligible(p) & is(Form, p, raw) -> set(Form, p, done)
query crowded = count(p: Protein where is(Form, p, done)) >= 2 & count(p: Protein where is(Form, p, raw)) >= 15
""")
        _, package, _ = compiled
        for closure_only in (True, False):
            with self.subTest(closure_only=closure_only):
                rows = check_queries(*compiled, closure_only=closure_only, max_checks=68)["queries"]
                row = rows["crowded"]
                self.assertEqual(row["verdict"], "NO")
                self.assertEqual(row["closureSize"], 4)
                self.assertEqual(verify_certificate(package, bytes.fromhex(row["queryCbor"]),
                                                    bytes.fromhex(row["resultCbor"]))[1], "NO")

    def test_witness_search_respects_tiny_budget(self):
        compiled = compile_text(population(32) + PROCESS + "query finish = count(x: Protein where is(Form, x, done)) == 32")
        row = check_queries(*compiled, max_checks=1)["queries"]["finish"]
        self.assertEqual(row["verdict"], "UNKNOWN")
        self.assertEqual(row["events"], [])
