"""Check that two concrete bindings leading to the same state remain two clocks."""

import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "engine"))
from mapping import MappingError, build_mapping


MODEL = """model SharedGate
entities Helper = A, B
entities Target = T
state Gate of T = closed, open
rule activate(h: Helper) when is(Gate, closed) -> set(Gate, open)
query opened = is(Gate, open)
query one_helper = is(Gate, open) without activate(B)
"""


class RateMappingTest(unittest.TestCase):
    def test_binding_multiplicity_intervention_and_budgets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gate.mol"
            path.write_text(MODEL, encoding="utf-8")
            rates = {"activate": {"value": Decimal("0.1"), "source": "test assumption"}}
            for name, members, rate in (("opened", ["A", "B"], "1/5"), ("one_helper", ["A"], "1/10")):
                graph = build_mapping(path, {"query": name, "rates": rates})
                edge, = graph["transitions"]
                self.assertEqual(graph["targetStates"], [edge["to"]])
                self.assertEqual(edge["rate"], rate)
                self.assertEqual([event["binding"] for event in edge["events"]], [[m] for m in members])
            for budget, code in (({"max_states": 1}, "STATE_LIMIT"), ({"max_checks": 1}, "CHECK_LIMIT")):
                with self.assertRaises(MappingError) as exc:
                    build_mapping(path, {"query": "opened", "rates": rates}, **budget)
                self.assertEqual(exc.exception.code, code)
