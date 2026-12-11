"""Shortest constructive witnesses for a single stock and unit transfer rules."""

from collections import defaultdict, deque

from finite import cbor

_MIN_EVENT_BYTES = len(cbor([1, [], [[3, 1, 0], [3, 2, 1]]]))


def _edge(sorts, guards, effects):
    if sorts or len(effects) != 2 or any(e[0] != 3 for e in effects):
        return None
    inc, dec = sorted(effects, key=lambda e: e[2])
    src, dst, unit = dec[1], inc[1], inc[3][0]
    one = [unit, 1, []]
    if src == dst or (inc[2], dec[2]) != (0, 1) or inc[3] != one or dec[3] != one:
        return None
    value = [unit, 0, [[src, 1]]]
    if any(g not in ([7, 5, value, one], [7, 4, value, [unit, 0, []]]) for g in guards):
        return None
    return src, dst


def transfer_plan(engine, start, target, forbid, states_left, checks_left, bytes_left):
    """Plan before charging any transitions. Every emitted step still needs replay."""
    if target[0] or not target[1] or any(g[0] != 7 or g[1] not in (4, 5) for g in target[1]):
        return None
    stocks = [(c, n) for c, n in zip(engine.count, start[2]) if n]
    if len(stocks) != 1:
        return None
    source, stock = stocks[0]
    demand = {}
    for _, op, left, right in target[1]:
        if left[1] or len(left[2]) != 1 or left[2][0][1] != 1 or right[2]:
            return None
        dst = left[2][0][0]
        need = right[1] + int(op == 4)
        if dst == source or dst in demand or not 0 < need <= engine.count[dst][1]:
            return None
        demand[dst] = need
    if sum(demand.values()) > stock:
        return None

    graph = defaultdict(list)
    for rid, rule in sorted(engine.rules.items()):
        if [0, rid] in forbid or [3, rid, []] in forbid:
            continue
        edge = _edge(*rule)
        if edge is None:
            return None
        src, dst = edge
        if engine.count[dst][1]:
            graph[src].append((dst, rid))
    queue, distance, parent = deque([source]), {source: 0}, {}
    while queue:
        src = queue.popleft()
        for dst, rid in graph[src]:
            if dst not in distance:
                distance[dst] = distance[src] + 1
                parent[dst] = src, rid
                queue.append(dst)
    if not demand.keys() <= parent.keys():
        return None
    # Each final token costs at least its directed distance from the only source.
    length = sum(distance[dst] * n for dst, n in demand.items())
    if length > min(states_left, checks_left - 1, bytes_left // _MIN_EVENT_BYTES):
        return None

    def actions():
        # Fill distant targets first. Their ancestors are still empty, so even
        # a unit-capacity intermediate can relay tokens one at a time.
        for node in sorted(demand, key=lambda c: (-distance[c], c)):
            path, current = [], node
            while current != source:
                current, rid = parent[current]
                path.append(rid)
            for _ in range(demand[node]):
                yield from reversed(path)

    return actions()
