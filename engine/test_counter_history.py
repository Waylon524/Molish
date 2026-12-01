"""Truth intervals of counter comparisons in replayed witnesses."""
import unittest

from molish import check_queries
from test_author_properties import compile_text


def origins(conditions):
    return {row["test"]: row["sinceStep"] for row in conditions if row["basis"] == "counter comparison"}


class CounterHistoryTests(unittest.TestCase):
    def test_threshold_across_atomic_updates_and_recovery(self):
        compiled = compile_text("""model Pool
entities Cell = P
counter Free of P unit molecule max 4
counter Bound of P unit molecule max 2
counter Cost of P unit molecule max 4
state Stage of P = start, first, second, third, fourth, done
initial Bound = 1 & Cost = 2
rule rise when is(Stage, start) -> increase Free by 1 & set(Stage, first)
rule grow when is(Stage, first) & Free + Bound >= Cost -> increase Cost by 1 & increase Free by 2 & set(Stage, second)
rule dip when is(Stage, second) & Free + Bound >= Cost -> decrease Free by 1 & decrease Bound by 1 & set(Stage, third)
rule restore when is(Stage, third) -> decrease Cost by 1 & set(Stage, fourth)
rule finish when is(Stage, fourth) & Free + Bound >= Cost -> increase Cost by 1 & increase Free by 1 & set(Stage, done)
query done = is(Stage, done) & Free + Bound >= Cost & Free + Bound == Cost & Free + Bound <= Cost & Free > 0 & Cost < 4 & Cost != 0
invariant no_surplus = not (Free + Bound > Cost)
""")
        plain = check_queries(*compiled)
        explained = check_queries(*compiled, explain=True)
        goal = explained["queries"]["done"]
        self.assertEqual(
            [origins(e["explanation"]["conditions"])["Free + Bound >= Cost"]
             for e in goal["events"] if e["rule"] in ("grow", "dip", "finish")], [1, 1, 4])
        self.assertEqual(origins(goal["goalConditions"]), {
            "Free + Bound >= Cost": 4, "Free + Bound == Cost": 4, "Free + Bound <= Cost": 3,
            "Free > 0": 1, "Cost < 4": 0, "Cost != 0": 0,
        })
        bad = explained["invariants"]["no_surplus"]["violation"]
        self.assertEqual(origins(bad["goalConditions"]), {"Free + Bound > Cost": 2})
        self.assertEqual(plain["modelCbor"], explained["modelCbor"])
        for field in ("queryCbor", "resultCbor"):
            self.assertEqual(goal[field], plain["queries"]["done"][field])
            self.assertEqual(bad[field], plain["invariants"]["no_surplus"]["violation"][field])

    def test_each_initial_case_has_its_own_origin(self):
        model = compile_text("""model Reserves
entities Cell = P
counter Stock of P unit molecule max 2
initial case Stock = 1
initial case Stock = 2
rule top_up when Stock < 2 -> increase Stock by 1
query each enough = Stock >= 2
""")
        cases = check_queries(*model, explain=True)["queries"]["enough"]["cases"]
        self.assertEqual({case["frames"][0]["counts"]["Stock"]: origins(case["goalConditions"])
                          for case in cases}, {1: {"Stock >= 2": 1}, 2: {"Stock >= 2": 0}})


if __name__ == "__main__":
    unittest.main()
