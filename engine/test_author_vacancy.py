import unittest

from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


def example(name):
    return (EXAMPLES / (name + ".mol")).read_text()


class VacancyAndExplanationTests(unittest.TestCase):
    def test_query_size_and_existential_binding(self):
        for count, enumerated_size in [(2, 135), (32, 448)]:
            complexes = [f"C{i}" for i in range(1, count + 1)]
            source = f"""model Vacancy
entities Subunit = Alpha, Beta
entities Complex = {', '.join(complexes)}
dynamic member(Subunit, Complex) key(1)
initial member(Alpha, C1)"""
            queries = """
query absent(s: Subunit, c: Complex) = not member(s, c)
query free(s: Subunit) = none member(s, _)
query enumerated(s: Subunit) = """ + " & ".join(f"not member(s, {c})" for c in complexes)
            model, package, engine = compile_text(source + queries)
            self.assertEqual(package, compile_text(source)[1])
            out = check_queries(model, package, engine)["queries"]
            self.assertEqual(out["absent"]["targetBinding"], {"s": "Alpha", "c": "C2"})
            for name, size in [("free", 123), ("enumerated", enumerated_size)]:
                self.assertEqual(out[name]["targetBinding"], {"s": "Beta"})
                self.assertEqual(out[name]["events"], [])
                self.assertEqual(len(bytes.fromhex(out[name]["queryCbor"])), size)

    def test_two_ends_composite_keys_and_templates(self):
        report = check_queries(*compile_text(example("receptor-occupancy")), explain=True)
        rows = report["queries"]
        self.assertEqual(rows["free_receptor"]["targetBinding"], {"r": "R2"})
        self.assertEqual(rows["free_ligand"]["targetBinding"], {"l": "L2"})
        event, = rows["second_pair"]["events"]
        self.assertEqual([g["test"] for g in event["explanation"]["conditions"]],
                         ["none binds(R2, _)", "none binds(_, L2)"])
        self.assertEqual(report["invariants"]["occupied_has_partner"]["status"], "PASS")

        base = """model ComplexKey
entities Protein = A, B
entities Site = X, Y
dynamic on(Protein, Site, Protein) key(3,1)
initial on(A, X, B)
template mark(p: entity, q: entity) when none on(p, _, q) -> add on(p, Y, q)
rule fill(p: Protein) = mark(p, A)
query filled = on(B, Y, A)
query occupied = none on(A, _, B)
"""
        rows = check_queries(*compile_text(base), explain=True)["queries"]
        self.assertEqual(rows["occupied"]["verdict"], "NO")
        event, = rows["filled"]["events"]
        self.assertEqual(event["explanation"]["keyChanges"][0]["positions"], [1, 3])
        self.assertEqual(event["explanation"]["conditions"][0]["test"], "none on(B, _, A)")
        for goal in ("none on(_, _, _)", "none on(A, X, _)", "none on(A, _, X)", "none on(A, _)"):
            with self.subTest(goal=goal), self.assertRaises(ValueError):
                compile_text(base + "query invalid = " + goal)
        for suffix in ("static fits(Protein, Site)\nquery invalid = none fits(A, _)",
                       "dynamic fits(Protein, Site)\nquery invalid = none fits(A, _)",
                       "rule invalid when on(A, X, B) -> none on(A, _, B)"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                compile_text(base + suffix)

    def test_transfer_sources_key_history_and_unmodified_certificates(self):
        compiled = compile_text(example("reversible-assembly"))
        plain = check_queries(*compiled)
        explained = check_queries(*compiled, explain=True)
        self.assertEqual(plain["modelCbor"], explained["modelCbor"])
        for name, row in plain["queries"].items():
            for field in ("verdict", "stats", "queryCbor", "resultCbor"):
                self.assertEqual(explained["queries"][name][field], row[field])
            self.assertNotIn("goalConditions", row)
        self.assertNotIn("explanation", plain["queries"]["transfer"]["events"][0])
        self.assertNotIn("goalConditions", explained["queries"]["held"])
        first, second = [e["explanation"] for e in explained["queries"]["transfer"]["events"]]
        self.assertEqual(first["ruleClaims"][0]["source"], "Notes")
        self.assertEqual(first["keyChanges"][0]["before"], ["Alpha", "C1"])
        self.assertIsNone(first["keyChanges"][0]["after"])
        self.assertEqual(second["keyChanges"], [{"relation": "member", "positions": [1], "values": ["Alpha"],
                          "before": None, "after": ["Alpha", "C2"], "previousChangeStep": 1}])
        compatible, absent = second["conditions"]
        self.assertEqual([(c["source"], c["stance"]) for c in compatible["factClaims"]],
                         [("Notes", "supports"), ("Review", "opposes")])
        self.assertEqual(absent["sinceStep"], 0)
        self.assertNotIn("factClaims", absent)

        swap = """\nrule swap when member(Alpha, C1) -> remove member(Alpha, C1) & add member(Alpha, C2)"""
        rows = check_queries(*compile_text(example("reversible-assembly") + swap), explain=True)["queries"]
        event, = rows["transfer"]["events"]
        change, = event["explanation"]["keyChanges"]
        self.assertEqual((change["before"], change["after"]), (["Alpha", "C1"], ["Alpha", "C2"]))

    def test_specialization_projection_and_partial_cases(self):
        row = check_queries(*compile_text(example("kinesin")), contact_views=["two_steps"],
                            explain=True)["queries"]["two_steps"]
        self.assertIn("next(Microtubule, S0, S1)", [g["test"] for g in row["events"][0]["explanation"]["conditions"]])
        self.assertTrue(all("explanation" not in event for event in row["projection"]["events"]))
        source = example("resource-pool")
        row = check_queries(*compile_text(source), max_initials=1, explain=True)["queries"]["complete"]
        self.assertEqual(row["verdict"], "UNKNOWN")
        self.assertNotIn("goalConditions", row)
        case, = row["cases"]
        self.assertEqual(case["events"][0]["explanation"]["conditions"][0]["values"], [1, 1])
        self.assertEqual(case["goalConditions"][0]["values"], [2, 2])
        failed = check_queries(*compile_text(source.replace("decrease Free by Cost & ", "")), explain=True)
        self.assertEqual(failed["invariants"]["conserved"]["violation"]["goalConditions"][0]["values"], [3, 2])
