import unittest

from finite03 import cbor
from molish import check_queries
from molish04 import dg, pack, parse, replay_witness, verify_closure, verify_conservation
from solver03 import bounded
from test_author_properties import EXAMPLES, compile_text


def source(name):
    return (EXAMPLES / (name + ".mol")).read_text()


def wire(row):
    return bytes.fromhex(row["queryCbor"]), bytes.fromhex(row["resultCbor"])


def claimed_result(model, query, start, index=0, version=8):
    inner = [dg(parse(model, 0)[0]), dg(parse(query, 1)[1]), 1, 1, 0, [[start, 5, index]]]
    return pack(2, [dg(model), dg(query), pack(2, inner, version)], version)


class Conservation(unittest.TestCase):
    def test_examples_and_wire_sizes(self):
        for name, old_bytes, new_bytes, old_states, checks in [
            ("resource-pool", 221, 186, 5, 4), ("dimerization", 283, 176, 17, 3),
            ("compartment-transfer", 166, 178, 1024, 5),
        ]:
            with self.subTest(model=name):
                model, package, engine = compiled = compile_text(source(name))
                old, new = [check_queries(*compiled, closure_only=legacy) for legacy in (True, False)]
                before, after = [r["invariants"]["conserved"]["violation"] for r in (old, new)]
                query, result = wire(after)
                old_query, old_result = wire(before)
                self.assertEqual((new["modelCbor"], query), (old["modelCbor"], old_query))
                self.assertEqual((len(old_result), len(result)), (old_bytes, new_bytes))
                self.assertEqual(before["stats"]["states"], old_states)
                self.assertEqual(after["stats"], dict(checks=checks, states=len(engine.start),
                                 ruleBindingsTested=0, targetBindingsTested=0))
                self.assertEqual((after["verdict"], after["stop"]), ("NO", "complete"))
                self.assertEqual(before["verdict"], "UNKNOWN" if old_states == 1024 else "NO")
                for start in engine.start:
                    case = dg(cbor(start))
                    index, rules = verify_conservation(package, query, result, case)
                    self.assertEqual(set(rules), set(engine.rules))
                    self.assertEqual(len(cbor(index)), 1)
                    if before["verdict"] == "NO":
                        self.assertTrue(verify_closure(package, query, old_result, case))

    def test_changed_stoichiometry_and_forgery(self):
        original = source("dimerization")
        compiled = compile_text(original)
        old = check_queries(*compiled)["invariants"]["conserved"]["violation"]
        query, result = wire(old)
        start, = compiled[2].start
        case = dg(cbor(start))
        for invalid in (1, [0]):
            with self.assertRaisesRegex(ValueError, "CONSERVATION_CONDITION"):
                verify_conservation(compiled[1], query, claimed_result(compiled[1], query, start, invalid), case)
        with self.assertRaisesRegex(ValueError, "RESULT_CASE_KIND"):
            verify_conservation(compiled[1], query, claimed_result(compiled[1], query, start, version=7), case)

        mutated = compile_text(original.replace("decrease Mono by 2", "decrease Mono by 1"))
        bad = check_queries(*mutated)["invariants"]["conserved"]
        self.assertEqual(bad["status"], "FAIL")
        new_query, witness = wire(bad["violation"])
        states, events, _, _ = replay_witness(mutated[1], new_query, witness, case)
        self.assertEqual(len(events), 1)
        self.assertEqual(bad["violation"]["events"][0]["rule"], "join")
        self.assertEqual(states[-1][2], (31, 1))
        self.assertEqual(bad["violation"]["conservationViolation"],
                         {"equality": "Mono + 2 * Dimer == 32", "unit": "molecule", "step": 1, "rule": "join",
                          "before": [32, 32], "after": [33, 32], "difference": 1})
        with self.assertRaisesRegex(ValueError, "RESULT_BINDING"):
            verify_conservation(mutated[1], new_query, result, case)
        with self.assertRaisesRegex(ValueError, "CONSERVATION_RULE"):
            verify_conservation(mutated[1], new_query, claimed_result(mutated[1], new_query, start), case)

    def test_both_sides_and_variable_update_amount(self):
        # Rate can change after the initial state. The rule identity must hold symbolically.
        text = """model Balance
entities Compartment = P
state Phase of P = now, later
counter A of P unit molecule max 9
counter B of P unit molecule max 9
counter Rate of P unit molecule max 2
initial A = 2 & B = 3 & Rate = 1
rule advance when A < 5 -> increase A by Rate & increase B by Rate
rule accelerate when Rate == 1 -> increase Rate by 1
query violation = is(Phase, now) & 1 + A != B
query equal = 1 + A == B
"""
        compiled = compile_text(text)
        queries = check_queries(*compiled)["queries"]
        proof = queries["violation"]["conservation"]
        self.assertEqual((proof["conditionIndex"], proof["equality"], proof["initialValue"]), (1, "1 + A == B", 3))
        rows = {r["rule"]: r["terms"] for r in proof["ruleDeltas"]}
        self.assertEqual(rows["advance"], [{"counter": "A", "factor": 1, "amount": "Rate"},
                                           {"counter": "B", "factor": -1, "amount": "Rate"}])
        self.assertEqual(rows["accelerate"], [])
        start, = compiled[2].start
        equal_query, _ = wire(queries["equal"])
        with self.assertRaisesRegex(ValueError, "CONSERVATION_CONDITION"):
            verify_conservation(compiled[1], equal_query, claimed_result(compiled[1], equal_query, start), dg(cbor(start)))
        changed = compile_text(text.replace("increase B by Rate", "increase B by 1"))
        bad = check_queries(*changed)["queries"]["violation"]
        self.assertEqual([event["rule"] for event in bad["events"]], ["accelerate", "advance"])

    def test_unreachable_unbalanced_rule_falls_back_to_closure(self):
        compiled = compile_text(source("dimerization") + "\nrule leak when Mono == 31 -> increase Mono by 1\n")
        row = check_queries(*compiled)["invariants"]["conserved"]["violation"]
        query, result = wire(row)
        case = dg(cbor(compiled[2].start[0]))
        self.assertEqual((row["verdict"], row["closureSize"]), ("NO", 17))
        self.assertEqual(len(verify_closure(compiled[1], query, result, case)), 17)

    def test_partial_budgets_initial_states_and_mixed_certificate(self):
        text = source("dimerization") + "\ninitial case Mono = 30 & Dimer = 1\ninitial case Mono = 31\n"
        model, package, engine = compiled = compile_text(text)
        target = model.invariants["conserved"]
        limited = check_queries(*compiled, max_initials=1)["invariants"]["conserved"]
        self.assertEqual(limited["status"], "UNKNOWN")
        good, bad = engine.start
        case_bytes = len(cbor([good, 5, 0]))
        self.assertEqual(bounded(engine, 0, target, [2, 2, 3, case_bytes], compact=True),
                         [2, 0, 4, [[good, 5, 0]]])
        self.assertEqual(bounded(engine, 0, target, [2, 100, 100, case_bytes - 1], compact=True), [2, 0, 5, []])
        full = check_queries(*compiled)["invariants"]["conserved"]
        self.assertEqual((full["status"], full["violation"]["events"]), ("FAIL", []))
        violation = full["violation"]["conservationViolation"]
        self.assertEqual((violation["step"], violation["rule"], violation["before"], violation["difference"]),
                         (0, None, None, -1))
        query, result = wire(full["violation"])
        verify_conservation(package, query, result, dg(cbor(good)))
        replay_witness(package, query, result, dg(cbor(bad)))
        with self.assertRaisesRegex(ValueError, "CONSERVATION_INITIAL_EQUALITY"):
            verify_conservation(package, query, claimed_result(package, query, bad), dg(cbor(bad)))
        unknown = [[], [], [0, 16]]
        with self.assertRaisesRegex(ValueError, "INITIAL"):
            verify_conservation(package, query, claimed_result(package, query, unknown), dg(cbor(unknown)))
        for limits in ([1, 1, 2, case_bytes], [1, 1, 3, case_bytes - 1]):
            body = parse(parse(query, 1)[1], 1, 3)
            body[4] = limits
            small_query = pack(1, [dg(package), pack(1, body, 3)])
            with self.assertRaisesRegex(ValueError, "CONSERVATION_BUDGET"):
                verify_conservation(package, small_query, claimed_result(package, small_query, good), dg(cbor(good)))
