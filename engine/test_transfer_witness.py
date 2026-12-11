import unittest
from unittest.mock import patch

from finite import cbor
from molir import check_witness_steps
from solver import bounded
from test_author_properties import EXAMPLES, compile_text

TRANSPORT = (EXAMPLES / "compartment-transfer.mol").read_text()
SPLIT = TRANSPORT + "\nquery split = NB >= 17 & ND >= 15\n"
BRANCH = """model Branch
entities Compartment = Stock, Cross, End
counter S of Stock unit molecule max 10
counter X of Cross unit molecule max 1
counter Y of End unit molecule max 10
initial S = 10
rule route when S > 0 -> increase X by 1 & decrease S by 1
rule relay when X >= 1 -> increase Y by 1 & decrease X by 1
rule direct when S >= 1 -> increase Y by 1 & decrease S by 1
query split = X >= 1 & Y > 8
"""


class TransferWitness(unittest.TestCase):
    def test_split_and_exact_budget(self):
        model, _, engine = compile_text(SPLIT)
        target, _ = model.queries["split"]
        stats = {}
        decision = bounded(engine, 0, target, [1, 63, 64, 65536], compact=True, stats=stats)
        self.assertEqual(decision[:3], [0, 1, 0])
        case, = decision[3]
        start, kind, (events, binding) = case
        self.assertEqual((kind, len(events), stats["states"], stats["checks"]), (0, 62, 63, 64))
        states = check_witness_steps(engine, start, events, binding, target, [])
        self.assertEqual(states[-1][2], (0, 17, 0, 15))
        for states, checks, size in ((62, 100000, 65536), (63, 63, 65536), (1024, 100000, len(cbor(case)) - 1)):
            decision = bounded(engine, 0, target, [1, states, checks, size], compact=True)
            self.assertEqual(decision[0], 2)
        self.assertEqual(bounded(engine, 0, target, [1, 1024, 100000, 65536], compact=False)[0], 2)

    def test_unit_capacity_intermediate_and_interventions(self):
        model, _, engine = compile_text(BRANCH)
        target, _ = model.queries["split"]
        direct = next(rid for rid, row in model.compiled_rules.items() if row[0] == "direct")
        for bans, expected in (([], 10), ([[0, direct]], 19), ([[3, direct, []]], 19)):
            result = bounded(engine, 0, target, [1, expected + 1, expected + 2, 65536], bans, compact=True)
            self.assertEqual(result[0], 0)
            start, _, (path, binding) = result[3][0]
            self.assertEqual(len(path), expected)
            self.assertEqual(check_witness_steps(engine, start, path, binding, target, bans)[-1][2], (0, 1, 9))

    def test_fallback_for_extra_effects_and_unreachable_targets(self):
        mixed = BRANCH.replace("increase Y by 1", "increase Y by 2").replace("X >= 1 & Y > 8", "Y >= 6")
        for source, verdict in ((mixed, 0), (BRANCH.replace("Y > 8", "Y > 9"), 1)):
            model, _, engine = compile_text(source)
            target, _ = model.queries["split"]
            limits = [1, 1024, 100000, 65536]
            result = bounded(engine, 0, target, limits, compact=True)
            self.assertEqual(result[0], verdict)
            self.assertEqual(result, bounded(engine, 0, target, limits, compact=False))

    def test_a_proposal_cannot_bypass_the_goal_check(self):
        model, _, engine = compile_text(SPLIT)
        target, _ = model.queries["split"]
        with patch("solver.transfer_plan", return_value=iter([])):
            result = bounded(engine, 0, target, [1, 1024, 100000, 65536], compact=True)
        self.assertEqual(result[0], 2)
