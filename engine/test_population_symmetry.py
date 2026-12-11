"""Replay population witnesses; reject missing classes, states and illegal renamings."""

from copy import deepcopy
import unittest

from finite import cbor
from molir import check_witness_steps, decode_cbor
from population_symmetry import check_population, population_case, population_cost
from test_author_properties import EXAMPLES, compile_text


LIMITS = [1, 1024, 100000, 65536]
SOURCE = (EXAMPLES / 'population-checkpoint.mol').read_text()
COUNT = "count(k: Kinetochore where is(Attachment, k, attached)) == 12"


def checkpoint(source, name):
    model, _, engine = compile_text(source)
    target, bans = model.queries[name] if name in model.queries else (model.invariants[name], [])
    return engine, engine.start[0], target, model.forbidden(bans)


class Population(unittest.TestCase):
    def test_count_and_all_have_named_shortest_witness_and_closed_orbits(self):
        for source in (SOURCE, SOURCE.replace(COUNT, "all is(Attachment, Kinetochore, attached)")):
            args = checkpoint(source, "onset")
            kind, (events, binding), states, checks = population_case(*args, LIMITS)
            self.assertEqual((kind, len(events), states), (0, 13, 14))
            self.assertEqual(len({e[1][0] for e in events[:-1]}), 12)
            check_witness_steps(*args[:2], events, binding, *args[2:])
            for name, size in (("attached_at_onset", 1), ("without_K1", 2)):
                args = checkpoint(source, name)
                kind, proof, states, checks = population_case(*args, LIMITS)
                self.assertEqual(kind, 12)
                decoded = decode_cbor(cbor(proof))
                self.assertEqual(population_cost(args[0], args[2], decoded), (states, checks))
                detail = check_population(*args, decoded, LIMITS)
                self.assertEqual(detail["classes"], size)
                self.assertLessEqual(detail["states"], 14)
                with self.assertRaisesRegex(ValueError, "BUDGET"):
                    check_population(*args, decoded, [1, states, checks - 1, 65536])

    def test_no_removed_states_bad_population_or_duplicate_rows(self):
        args = checkpoint(SOURCE, "attached_at_onset")
        proof = decode_cbor(cbor(population_case(*args, LIMITS)[1]))
        for bad in (proof[1:], proof[:-1], proof + [proof[-1]], list(reversed(proof))):
            with self.assertRaises(ValueError):
                check_population(*args, bad, LIMITS)
        fake = deepcopy(proof)
        fake[0][2][0][0][1] = 2**32 - 1
        with self.assertRaisesRegex(ValueError, "MULTIPLICITY"):
            check_population(*args, fake, LIMITS)
        args = checkpoint(SOURCE, "without_K1")
        witness = population_case(*args, LIMITS)[1]
        with self.assertRaisesRegex(ValueError, "CLASSES"):
            check_population(*args[:3], [], witness, LIMITS)

    def test_different_local_states_named_exceptions_and_aggregate_guard(self):
        base = """model Many
entities Task = A, B, C, D, E, F, G, H
entities System = Cell
state Stage of Task = new, bound, ready
state Gate of Cell = closed, open
rule bind(t: Task) when is(Stage, t, new) -> set(Stage, t, bound)
rule complete(t: Task) when is(Stage, t, bound) -> set(Stage, t, ready)
rule activate when count(t: Task where is(Stage, t, ready)) >= 7 -> set(Gate, open)
query spared = is(Gate, open) & is(Stage, H, new)
query crowded = is(Gate, open) & is(Stage, H, new) & is(Stage, A, new)
"""
        for name, expected in (("spared", 0), ("crowded", 12)):
            args = checkpoint(base, name)
            kind, proof, _, _ = population_case(*args, LIMITS)
            self.assertEqual(kind, expected)
            if kind == 0:
                self.assertEqual(len(proof[0]), 15)
                check_witness_steps(*args[:2], *proof, *args[2:])
            else:
                detail = check_population(*args, proof, LIMITS)
                self.assertEqual(detail["classes"], 2)

    def test_count_rule_binding_and_track_specialization(self):
        source = """model Arms
entities Part = A, B
entities Complex = C, D
dynamic holds(Part, Complex)
initial holds(A, C)
rule attach(c: Complex) when count(p: Part where holds(p, c)) == 1 -> add holds(B, c)
query bound_both = holds(B, C)
"""
        m, _, e = compile_text(source)
        self.assertFalse(m.diagnostics)
        self.assertIsNotNone(e.step(e.start[0], 1, [m.entities['C'][0]]))
        self.assertIsNone(e.step(e.start[0], 1, [m.entities['D'][0]]))
        from local_rules import lower_rules
        from member_count import LOCAL
        from finite import C, V, template
        guard = [12, 7, [[2, 1, [LOCAL, V(0)]]], 0, 1]
        record = template(1, [3, 3], [[4, C(99), V(0), V(1)], guard], [])
        lowered, _ = lower_rules({'attach': (record, None)}, {3: [4, 5]}, [(99, [4, 5])])
        self.assertEqual(lowered[0][3], [[12, 7, [[2, 1, [LOCAL, C(4)]]], 0, 1]])
