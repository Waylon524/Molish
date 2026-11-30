"""32-station acceptance and equivalence checks for local matching and playback proofs."""

import unittest
from pathlib import Path
from unittest.mock import patch

from author import AuthorModel
from finite03 import Engine
from molish import check_queries
from molish04 import pack, parse, project
from solver03 import RuleBindings, bounded

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "author"
SOURCE = (EXAMPLES / "kinesin-32.mol").read_text(encoding="utf-8")


def compile_text(source):
    model = AuthorModel()
    model.read(source, "test.mol")
    return model, *model.package()


class AuthorProperties(unittest.TestCase):
    def test_32_sites_and_chemical_gate(self):
        model, package, engine = compile_text(SOURCE)
        report = check_queries(model, package, engine, contact_views=["two_steps"])
        two = report["queries"]["two_steps"]
        self.assertEqual(two["verdict"], "YES")
        self.assertEqual([event["rule"] for event in two["events"]], ["lift", "release_Pi", "land"] * 2)
        self.assertEqual([frame["states"]["Phosphate"] for frame in two["frames"]],
                         ["released", "retained", "released", "released", "retained", "released", "released"])
        self.assertEqual(two["frames"][-1]["contacts"], {"HeadA": "S2", "HeadB": "S3"})
        self.assertEqual(report["queries"]["without_Pi_release"]["closureSize"], 2)
        self.assertEqual(report["invariants"]["supported"]["status"], "PASS")
        self.assertEqual(report["invariants"]["supported"]["violation"]["closureSize"], 91)
        self.assertTrue(all(e["status"] == "PASS" for e in report["expectations"].values()))
        self.assertLess(two["stats"]["checks"], 100_000)

        # Same mechanism before specializing the author rules. Meter raw bindings
        # even when an index can rule them out without calling Engine.step().
        core = parse(parse(package, 0)[0], 0, 3)
        core[8] = [record for record, _ in model.rules.values()]
        target, _ = model.queries["two_steps"]
        raw = bounded(Engine(core), 0, target, [1, 1024, 100_000, 65536])
        self.assertEqual(raw[:3], [2, 0, 4])

        view = two["projection"]
        self.assertEqual(view["fineEventIndices"], [0, 2, 3, 5])
        self.assertEqual([e["rule"] for e in view["events"]], ["lift", "land"] * 2)
        original = check_queries(*compile_text((EXAMPLES / "kinesin.mol").read_text()))
        simple = original["queries"]["two_steps"]
        self.assertEqual(view["frames"], simple["frames"])
        self.assertEqual([e["binding"] for e in view["events"]], [e["binding"] for e in simple["events"]])
        inputs = [package, bytes.fromhex(two["queryCbor"]), bytes.fromhex(two["resultCbor"]),
                  bytes.fromhex(view["modelCbor"]), bytes.fromhex(view["queryCbor"])]
        certificate = parse(bytes.fromhex(view["certificateCbor"]), 6)
        next(row for row in certificate[3] if row[2] != [0])[2] = [0]
        with self.assertRaisesRegex(ValueError, "HIDDEN_CHANGE"):
            project(*inputs, pack(6, certificate))

    def test_mutant_expectations_and_exhaustion(self):
        guard = "bound(support, b) & next(Microtubule, a, b)"
        self.assertEqual(SOURCE.count(guard), 1)
        mutant = check_queries(*compile_text(SOURCE.replace(guard, "next(Microtubule, a, b)")))
        inv = mutant["invariants"]["supported"]
        self.assertEqual(inv["status"], "FAIL")
        self.assertEqual([e["binding"][0] for e in inv["violation"]["events"]], ["HeadA", "HeadB"])
        self.assertEqual([e["rule"] for e in inv["violation"]["events"]], ["lift", "lift"])
        self.assertEqual([f["contacts"] for f in inv["violation"]["frames"]],
                         [{"HeadA": "S0", "HeadB": "S1"}, {"HeadB": "S1"}, {}])
        model = compile_text(SOURCE.replace("expect reachable two_steps", "expect unreachable two_steps"))
        self.assertEqual(check_queries(*model)["expectations"]["two_steps"]["status"], "FAIL")
        limited = check_queries(*model, max_checks=1, contact_views=["two_steps"])
        self.assertEqual(limited["invariants"]["supported"]["status"], "UNKNOWN")
        self.assertEqual(limited["expectations"]["two_steps"]["status"], "UNKNOWN")
        self.assertNotIn("projection", limited["queries"]["two_steps"])

    def test_views_are_external_and_expose_the_projected_goal(self):
        model = compile_text((EXAMPLES / "competitive-inhibition.mol").read_text())
        full = check_queries(*model)
        selected = check_queries(*model, contact_views=["recovery", "competition"])
        view = selected["queries"]["recovery"].pop("projection")
        self.assertEqual(selected, full)
        self.assertEqual(view["goal"], {"retained": ["detached(Substrate)"], "omitted": ["is(Form, product)"]})
        self.assertEqual(view["fineEventIndices"], [0, 1, 3])
        self.assertEqual(full["queries"]["recovery"]["events"][2]["rule"], "catalyze")
        with self.assertRaisesRegex(ValueError, "visible target condition"):
            check_queries(*model, contact_views=["no_catalysis"])
        with self.assertRaisesRegex(ValueError, "unknown contact-view query"):
            check_queries(*model, contact_views=["unknown"])
        with self.assertRaisesRegex(ValueError, "check --contacts QUERY"):
            compile_text(SOURCE + "\nproject two_steps onto contacts")

    def test_state_model_without_occupancy(self):
        source = (EXAMPLES / "protein-activation.mol").read_text()
        model, package, engine = compile_text(source)
        self.assertEqual(engine.rels, {})
        self.assertEqual(engine.sort, {model.groups["Protein"][0]: {model.entities["P"][0]}})
        self.assertEqual(engine.track, {})
        report = check_queries(model, package, engine)
        path = report["queries"]["activation"]
        self.assertEqual([e["rule"] for e in path["events"]], ["process", "activate"])
        self.assertEqual(path["frames"][-1]["states"], {"Form": "processed", "Activity": "active"})
        chain = report["queries"]["without_processing"]["unreachableChain"]["steps"]
        self.assertEqual(chain[0], {"condition": "is(Form, processed)", "reason": "no permitted writer"})
        self.assertEqual(report["invariants"]["inactive_precursor"]["violation"]["closureSize"], 3)
        with self.assertRaisesRegex(ValueError, "requires an occupancy relation"):
            check_queries(model, package, engine, contact_views=["activation"])
        # Importing unused templates must not change a mechanism package.
        self.assertEqual(compile_text("use occupancy\n" + source)[1], package)
        self.assertFalse(compile_text(source.replace("entities Protein", "actors Protein"))[2].rels)
        sites = source + "\nsites Station = X, Y\ntrack MT = X, Y\nquery adjacent = next(MT, X, Y)"
        self.assertFalse(compile_text(sites)[2].rels)
        with self.assertRaisesRegex(ValueError, "undeclared occupancy"):
            check_queries(*compile_text(sites + "\nquery empty = vacant(X)"))

    def test_local_rules_preserve_all_named_successors(self):
        # Restricted sorts, a constant, a repeated variable and a separate
        # adjacency component exercise substitutions beyond the stride example.
        source = (EXAMPLES / "kinesin.mol").read_text() + """
rule fixed(h: Head, b: Station) when next(Microtubule, S0, b) & bound(h, b) -> vacate(h, b)
rule impossible(h: Head, a: Station) when next(Microtubule, a, a) -> occupy(h, a)
rule independent(h: Head, a: Station, b: Station, c: Station, d: Station) when next(Microtubule, a, b) & next(Microtubule, c, d) & bound(h, a) -> vacate(h, a)
sites Extra = East, West
track Other = East, West
rule wrong_sort(h: Head, a: Station) when next(Other, East, a) -> occupy(h, a)
"""
        model, package, fast = compile_text(source)
        core = parse(parse(package, 0)[0], 0, 3)
        core[8] = [record for record, _ in model.rules.values()]
        raw = Engine(core)
        names = {rec[1]: name for name, (rec, _) in model.rules.items()}
        stack, seen = list(raw.start), set(raw.start)
        while stack:
            state = stack.pop()
            expected = {(s, names[r], tuple(b)) for s, (r, b, _) in raw.edges(state)}
            actual = {(s, model.compiled_rules[r][0], fast.args(model.compiled_rules[r][1], b))
                      for s, (r, b, _) in fast.edges(state)}
            self.assertEqual(actual, expected)
            for end, _, _ in expected:
                if end not in seen:
                    seen.add(end)
                    stack.append(end)

    def test_index_preserves_reference_order_and_budget_boundaries(self):
        from itertools import product
        model, _, engine = compile_text((EXAMPLES / "kinesin.mol").read_text())
        target = model.queries["two_steps"][0]
        plans = list(engine.rules.items())
        for rule, (sorts, guards, _) in plans:
            plan = RuleBindings(engine, sorts, guards)
            for state in engine.start:
                expected = [(i, b) for i, b in enumerate(engine.domain_bindings(sorts))
                            if plan.contact is None or engine.guards(state, [plan.contact], b)]
                self.assertEqual(list(plan.candidates(state)), expected)
        for limit in [1, 2, 11, 35, 56, 72, 100, 200]:
            budgets = [1, 1024, limit, 65536]
            sparse = bounded(engine, 0, target, budgets)
            with patch.object(RuleBindings, "candidates", lambda p, state: enumerate(product(*p.domains))):
                self.assertEqual(sparse, bounded(engine, 0, target, budgets))
