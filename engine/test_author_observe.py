"""Fact-level readings of verified author-language events."""
import unittest

from author import CONTACT
from author_observe import prepare_observation
from molish import check_queries
from test_author_properties import compile_text


class ObservationReaderTests(unittest.TestCase):
    def test_member_slot_and_atomic_exchange(self):
        source = """model Exchange
entities Unit = A, B
state Form of Unit = raw, ready
dynamic holds(Unit, Unit) key(1)
initial holds(A, A)
rule swap(p: Unit) when holds(p, A) -> remove holds(p, A) & add holds(p, B) & set(Form, p, ready)
query changed = holds(A, B)
"""
        model, package, engine = compile_text(source)
        row = check_queries(model, package, engine)["queries"]["changed"]
        observe = prepare_observation(model, ["holds", "field:Form", "Form"], has_occupancy=False)
        self.assertEqual(observe(row), {
            "selectors": ["Form", "holds"],
            "initial": {"Form": {"kind": "field", "group": "Unit", "values": {"A": "raw", "B": "raw"}},
                        "holds": {"kind": "relation", "tuples": [["A", "A"]]}},
            "steps": [{"step": 1, "rule": "swap", "binding": {"p": "A"}, "changes": [
                {"name": "Form", "arguments": ["A"], "before": "raw", "after": "ready"},
                {"name": "holds", "arguments": ["A", "A"], "before": True, "after": False},
                {"name": "holds", "arguments": ["A", "B"], "before": False, "after": True},
            ]}],
        })

    def test_named_bound_slot_and_occupancy_are_distinct(self):
        source = """model Overlap
use occupancy
actors Ligand = L
sites Pocket = S
state bound of L = free, occupied
rule attach = bind(L, S) also set(bound, occupied)
query attached = bound(L, S)
"""
        model, package, engine = compile_text(source)
        row = check_queries(model, package, engine)["queries"]["attached"]
        def select(*names):
            return prepare_observation(model, names, has_occupancy=CONTACT in engine.rels)
        with self.assertRaisesRegex(ValueError, "ambiguous observable bound"):
            select("bound")
        for names in [(), ("state:L",), ("field:bound",), ("relation:missing",)]:
            with self.subTest(names=names), self.assertRaises(ValueError):
                select(*names)
        both = select("relation:bound", "state:bound")(row)
        self.assertEqual(both["initial"], {"relation:bound": {"kind": "relation", "tuples": []},
                                          "state:bound": {"kind": "state", "owner": "L", "value": "free"}})
        self.assertEqual(both["steps"], [{"step": 1, "rule": "attach", "changes": [
            {"name": "relation:bound", "arguments": ["L", "S"], "before": False, "after": True},
            {"name": "state:bound", "before": "free", "after": "occupied"},
        ]}])

    def test_comparison_uses_effective_value_and_case_initial(self):
        source = """model Stock
entities Container = Pool
counter Count of Pool unit molecule max 2
state Status of Pool = raw, ready
initial case Count = 0
initial case Count = 1
rule finish when is(Status, raw) -> set(Status, ready) & increase Count by 0
query each done = is(Status, ready)
"""
        model, package, engine = compile_text(source)
        rows = check_queries(model, package, engine)["queries"]["done"]["cases"]
        observe = prepare_observation(model, ["Count"], has_occupancy=False)
        seen = []
        for row in rows:
            view = observe(row)
            initial = view["initial"]["Count"]
            self.assertEqual((initial["owner"], initial["unit"]), ("Pool", "molecule"))
            seen.append(initial["value"])
            self.assertEqual(view["steps"], [])
            self.assertEqual(len(row["events"]), 1)
        self.assertCountEqual(seen, [0, 1])


if __name__ == "__main__":
    unittest.main()
