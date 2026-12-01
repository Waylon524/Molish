"""Exhaustively check the native runtime against an independent finite model."""
import itertools
import unittest

from author import AuthorModel
from molish import check_queries


class IndependentTransferOracle(unittest.TestCase):
    def test_all_assignments_and_bound_transfers(self):
        names = ("A", "B", "C", "D")
        edges = {("A", "B"), ("B", "C"), ("C", "A"), ("D", "A")}
        source = [
            "model Transfer",
            "entities Protein = A, B, C, D",
            "state Mark of Protein = off, on",
            "static transfers(Protein, Protein)",
            "fact " + " & ".join(f"transfers({a}, {b})" for a, b in sorted(edges)),
            "initial is(Mark, A, on)",
            "rule move(p: Protein, q: Protein) when transfers(p, q) & is(Mark, p, on) & is(Mark, q, off) -> set(Mark, p, off) & set(Mark, q, on)",
        ]
        goals = {}
        for index, excluded in enumerate((None, ("A", "B"), ("B", "C"))):
            # The reference state is just the name of the current token owner.
            # Reachability is graph traversal without Molish parsing or transition code.
            reached, pending = {"A"}, ["A"]
            while pending:
                here = pending.pop()
                for edge in edges:
                    a, b = edge
                    if a == here and edge != excluded and b not in reached:
                        reached.add(b)
                        pending.append(b)
            for bits in itertools.product((0, 1), repeat=len(names)):
                key = f"case{index}_" + "".join(map(str, bits))
                owners = [name for name, bit in zip(names, bits) if bit]
                conditions = [f"is(Mark, {name}, {'on' if bit else 'off'})" for name, bit in zip(names, bits)]
                rule_filter = f" without move({', '.join(excluded)})" if excluded else ""
                source.append(f"query {key} = " + " & ".join(conditions) + rule_filter)
                reachable = len(owners) == 1 and owners[0] in reached
                goals[key] = (reachable, owners, excluded)
        model = AuthorModel()
        model.read("\n".join(source), "finite-transfer.mol")
        package, engine = model.package()
        for budget in (100_000, 1):
            rows = check_queries(model, package, engine, max_checks=budget)["queries"]
            self.assertEqual(set(rows), set(goals))
            unknown = 0
            for name, (reachable, owners, excluded) in goals.items():
                with self.subTest(query=name, budget=budget):
                    row = rows[name]
                    if row["verdict"] == "UNKNOWN":
                        unknown += 1
                        continue
                    self.assertEqual(row["verdict"], "YES" if reachable else "NO")
                    if reachable:
                        holder = "A"
                        for event in row["events"]:
                            self.assertEqual(event["rule"], "move")
                            move = tuple(event["binding"])
                            self.assertIn(move, edges)
                            self.assertNotEqual(move, excluded)
                            self.assertEqual(move[0], holder)
                            holder = move[1]
                        self.assertEqual([holder], owners)
            if budget == 1:
                self.assertGreater(unknown, 0)
            else:
                self.assertEqual(unknown, 0)
