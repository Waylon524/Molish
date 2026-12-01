"""Deterministic maximum matching and minimum vertex cover of a finite bipartite graph."""

from collections import defaultdict, deque


def matching_cover(edges, *, limit=None):
    """Return a left-to-right matching and the two halves of a cover, or None on budget."""
    adjacency = defaultdict(set)
    visits = 0
    for left, right in edges:
        visits += 1
        if limit is not None and visits > limit:
            return None
        adjacency[left].add(right)
    neighbors = {left: sorted(rights) for left, rights in adjacency.items()}
    left_match, right_match = {}, {}

    def alternate(roots):
        # Follow unmatched edges to the right, then a matched edge back to the left.
        nonlocal visits
        seen = set(roots)
        queue = deque(roots)
        parent = {}
        while queue:
            left = queue.popleft()
            for right in neighbors[left]:
                visits += 1
                if limit is not None and visits > limit:
                    return None
                if left_match.get(left) == right or right in parent:
                    continue
                parent[right] = left
                if right not in right_match:
                    # Flip this augmenting path back to its unmatched root.
                    while right is not None:
                        left = parent[right]
                        old = left_match.get(left)
                        left_match[left], right_match[right] = right, left
                        right = old
                    return seen, parent
                other = right_match[right]
                if other not in seen:
                    seen.add(other)
                    queue.append(other)
        return seen, parent

    for left in sorted(neighbors):
        if alternate([left]) is None:
            return None
    # After maximum matching, alternating reachability from all free left
    # vertices yields a cover: unreachable left plus reachable right vertices.
    reached = alternate(sorted(neighbors.keys() - left_match.keys()))
    if reached is None:
        return None
    left_seen, right_seen = reached
    return left_match, sorted(neighbors.keys() - left_seen), sorted(right_seen)
