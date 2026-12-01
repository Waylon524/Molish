"""Enum conditions identify the step that established the current value in each witness."""

import unittest

from molish import check_queries
from test_author_properties import EXAMPLES, compile_text


def state_origins(conditions):
    return {item["test"]: item["sinceStep"] for item in conditions if item["basis"] == "state"}


class StateHistoryTests(unittest.TestCase):
    def test_biological_witnesses(self):
        cases = [
            ("competitive-inhibition", "recovery", "release_product", "is(Form, product)", [3]),
            ("kinesin-32", "two_steps", "land", "is(Phosphate, released)", [2, 5]),
            ("channel-gating", "via_voltage", "transit", "is(Gate, open)", [1]),
        ]
        for filename, query, rule, condition, origins in cases:
            with self.subTest(model=filename):
                compiled = compile_text((EXAMPLES / (filename + ".mol")).read_text())
                plain = check_queries(*compiled)["queries"][query]
                explained = check_queries(*compiled, explain=True)["queries"][query]
                self.assertEqual([state_origins(event["explanation"]["conditions"])[condition]
                                  for event in explained["events"] if event["rule"] == rule], origins)
                self.assertEqual(explained["queryCbor"], plain["queryCbor"])
                self.assertEqual(explained["resultCbor"], plain["resultCbor"])
                self.assertNotIn("goalConditions", plain)

    def test_reassign_restore_and_member_isolation(self):
        compiled = compile_text("""model Processing
entities Protein = P, Q
state Form of Protein = raw, primed, processed
state Tag of Protein = only
state Active of P = no, yes
state Stage of P = start, first, second, third, final
rule prime when is(Stage, start) -> set(Form, P, primed) & set(Active, yes) & set(Stage, first)
rule mark when is(Stage, first) -> set(Form, P, primed) & set(Form, Q, processed) & set(Active, yes) & set(Stage, second)
rule process when is(Stage, second) & is(Form, P, primed) & is(Active, yes) -> set(Form, P, processed) & set(Stage, third)
rule reset when is(Stage, third) & is(Form, P, processed) -> set(Form, P, raw) & set(Active, no) & set(Stage, final)
query done = is(Stage, final) & is(Form, P, raw) & is(Form, Q, processed) & is(Active, no) & is(Tag, Q, only)
""")
        case = check_queries(*compiled, explain=True)["queries"]["done"]
        _, _, process, reset = case["events"]
        guards = state_origins(process["explanation"]["conditions"])
        self.assertEqual(guards["is(Form, P, primed)"], 1)
        self.assertEqual(guards["is(Active, yes)"], 1)
        self.assertEqual(state_origins(reset["explanation"]["conditions"])["is(Form, P, processed)"], 3)
        self.assertEqual(state_origins(case["goalConditions"]), {
            "is(Stage, final)": 4, "is(Form, P, raw)": 4, "is(Form, Q, processed)": 2,
            "is(Active, no)": 4, "is(Tag, Q, only)": 0,
        })

    def test_initial_and_one_step_paths_are_independent(self):
        compiled = compile_text("""model Assembly
entities Protein = P
state Form of Protein = free, assembled
state Gate of P = closed, open
initial case is(Form, P, free) & is(Gate, closed)
initial case is(Form, P, assembled) & is(Gate, open)
rule assemble when is(Form, P, free) & is(Gate, closed) -> set(Form, P, assembled) & set(Gate, open)
query each ready = is(Form, P, assembled) & is(Gate, open)
""")
        cases = check_queries(*compiled, explain=True)["queries"]["ready"]["cases"]
        self.assertCountEqual([len(case["events"]) for case in cases], [0, 1])
        for case in cases:
            step = len(case["events"])
            self.assertEqual(state_origins(case["goalConditions"]), {"is(Form, P, assembled)": step, "is(Gate, open)": step})
            if step:
                self.assertEqual(state_origins(case["events"][0]["explanation"]["conditions"]),
                                 {"is(Form, P, free)": 0, "is(Gate, closed)": 0})
