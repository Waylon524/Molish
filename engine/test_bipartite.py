import unittest
from itertools import permutations, product

from bipartite import matching_cover


class MatchingTests(unittest.TestCase):
    def test_all_three_by_three_graphs_against_direct_assignment(self):
        # Both sides use the same numbers. A vertex is identified by its side as well as its ID.
        ids = (1, 2, 3)
        possible = list(product(ids, repeat=2))
        for mask in range(1 << len(possible)):
            edges = {pair for i, pair in enumerate(possible) if mask & (1 << i)}
            # Every partial matching extends to a permutation of the full bipartite graph.
            best = max(sum(pair in edges for pair in zip(ids, order)) for order in permutations(ids))
            matching, left, right = matching_cover(edges)
            with self.subTest(mask=mask):
                self.assertEqual(len(matching), best)
                self.assertEqual(len(set(matching.values())), best)
                self.assertTrue(set(matching.items()) <= edges)
                self.assertEqual(len(left) + len(right), best)
                self.assertTrue(all(x in left or y in right for x, y in edges))
