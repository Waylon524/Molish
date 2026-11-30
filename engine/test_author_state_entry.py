"""Fixed-state entry bans through the author compiler, solver and projection verifier."""

import unittest

from molish import check_queries
from molish04 import make_result, replay_witness, verify_query
from test_author_properties import EXAMPLES, compile_text


class StateEntryTests(unittest.TestCase):
    def test_processing_route_and_processed_state(self):
        source = (EXAMPLES / "protein-activation.mol").read_text()
        backup = source + "\nrule alternative when is(Form, precursor) -> set(Form, processed)"
        for mechanism, route in [(source, []), (backup, ["alternative", "activate"])]:
            compiled = compile_text(mechanism)
            report = check_queries(*compiled)
            rows = report["queries"]
            blocked = rows["without_processed_state"]
            self.assertEqual(blocked["verdict"], "NO")
            self.assertEqual(blocked["unreachableChain"]["steps"][0],
                             {"condition": "is(Form, processed)", "reason": "entry forbidden"})
            self.assertEqual([event["rule"] for event in rows["without_processing"]["events"]], route)
            self.assertEqual(rows["without_processing"]["verdict"], "YES" if route else "NO")
            ordinary = bytes.fromhex(rows["activation"]["queryCbor"])
            restricted = bytes.fromhex(blocked["queryCbor"])
            self.assertEqual(len(restricted) - len(ordinary), 4)
            self.assertEqual(verify_query(compiled[1], restricted)[3], [[1, 1, 1]])
            mechanism_only = "\n".join(line for line in mechanism.splitlines()
                                       if not line.startswith(("query ", "invariant ", "expect ")))
            self.assertEqual(compiled[1], compile_text(mechanism_only)[1])

    def test_channel_initially_closed_or_already_open(self):
        source = (EXAMPLES / "channel-gating.mol").read_text()
        compiled = compile_text(source)
        report = check_queries(*compiled)
        self.assertTrue(all(item["status"] == "PASS" for item in report["expectations"].values()))
        rows = report["queries"]
        self.assertEqual([e["rule"] for e in rows["via_voltage"]["events"]], ["open_by_voltage", "transit"])
        self.assertEqual(rows["open_without_entry"]["unwrittenCondition"]["condition"], "is(Gate, open)")
        steps = rows["without_opening"]["unreachableChain"]["steps"]
        self.assertEqual(steps[0], {"condition": "is(Gate, open)", "reason": "entry forbidden"})
        self.assertEqual(steps[1], {"condition": "passed(I, C)", "writers": [
            {"rule": "transit", "arguments": ["I"], "blockedBy": [0]}]})
        model, package, engine = compile_text(source + "\ninitial is(Gate, open)")
        report = check_queries(model, package, engine)
        rows = report["queries"]
        self.assertEqual(rows["without_opening"]["verdict"], "YES")
        self.assertEqual([e["rule"] for e in rows["without_opening"]["events"]], ["transit"])
        opened = rows["open_without_entry"]
        self.assertEqual((opened["verdict"], opened["events"]), ("YES", []))

        # Construct real close/reopen deltas and submit them under the entry ban.
        # This catches a verifier that silently accepts re-entry because the initial gate was open.
        query = bytes.fromhex(opened["queryCbor"])
        start, = engine.start
        ids = {name: rid for rid, (name, _) in model.compiled_rules.items()}
        closed, close_delta = engine.step(start, ids["close"], [], verify_query(package, query)[3])
        for name in ("open_by_signal", "open_by_voltage"):
            _, open_delta = engine.step(closed, ids[name], [])
            events = [[ids["close"], [], close_delta], [ids[name], [], open_delta]]
            forged = make_result(package, query, start, events)
            with self.subTest(rule=name), self.assertRaisesRegex(ValueError, "TRACE"):
                replay_witness(package, query, forged, bytes.fromhex(report["caseId"]))

    def test_projection_with_rule_and_slot_sharing_an_id(self):
        source = (EXAMPLES / "competitive-inhibition.mol").read_text()
        compiled = compile_text(source + """
query docked = bound(Substrate, ActiveSite) without bind_inhibitor, entering is(Form, product), release_product()
query same = bound(Substrate, ActiveSite) without entering is(Form,product),release_product(),bind_inhibitor, entering is(Form, product)
""")
        model, package, _ = compiled
        self.assertEqual(model.compiled_rules[model.slots["Form"][0]][0], "bind_substrate")
        rows = check_queries(*compiled, contact_views=["docked"])["queries"]
        fine = rows["docked"]
        self.assertEqual(fine["queryCbor"], rows["same"]["queryCbor"])
        self.assertEqual(fine["disabled"], ["bind_inhibitor", "entering is(Form, product)", "release_product()"])
        fine_bans = verify_query(package, bytes.fromhex(fine["queryCbor"]))[3]
        self.assertEqual([ban[0] for ban in fine_bans], [0, 1, 3])
        view = fine["projection"]
        coarse_bans = verify_query(bytes.fromhex(view["modelCbor"]), bytes.fromhex(view["queryCbor"]))[3]
        self.assertEqual(coarse_bans, [fine_bans[0], fine_bans[2]])
        self.assertEqual([e["rule"] for e in view["events"]], ["release_inhibitor", "bind_substrate"])

    def test_invalid_targets_and_existing_rule_named_entering(self):
        source = """model Naming
entities Protein = P
state Form of P = raw, processed
state Mark of Protein = off, on
rule entering(p: Protein) when is(Form, raw) -> set(Mark, p, on)
"""
        for text, message in [("entering is(Mark, P, on)", "fixed_state"),
                              ("entering is(Missing, off)", "fixed_state"),
                              ("entering is(Form, other)", "unknown value other for Form"),
                              ("entering bound(P, X)", "fixed_state")]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "test.mol:6: .*" + message):
                compile_text(source + "query bad = is(Form, raw) without " + text)
        model, package, engine = compile_text(source + """
query mixed = is(Mark, P, on) without entering (P), entering is(Form, raw)
query rule_only = is(Mark, P, on) without entering
""")
        rows = check_queries(model, package, engine)["queries"]
        self.assertEqual(verify_query(package, bytes.fromhex(rows["mixed"]["queryCbor"]))[3],
                         [[1, 1, 0], [3, 1, [1]]])
        self.assertEqual(rows["rule_only"]["disabled"], ["entering"])
