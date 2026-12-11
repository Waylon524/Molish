"""Per-initial proof environment. Author names are presentation metadata only."""

from collections import defaultdict

from author_counts import COMPARISONS
from finite import cbor, make_state
from linear_proof import (CLOSED, CONSERVE, DERIVE, FACT, GOAL, INDUCT, MAX_NODES,
                          comparison, cost, find_combinations, negate, references)
from molir import parse


def remap(rows, indices):
    return [sorted([tag, indices[index] if tag == FACT else index, side, weight]
                   for tag, index, side, weight in terms) for terms in rows]


class ProofContext:
    """Only verified theorems and fully proved invariants may enter this table."""

    def __init__(self, engine):
        self.engine = engine
        self.nodes = defaultdict(list)
        self.claims = defaultdict(list)
        self.names = defaultdict(list)
        self.index = defaultdict(dict)
        self.identities = {}

    def _add(self, start, name, guard, node):
        self.index[start][name] = len(self.nodes[start])
        self.nodes[start].append(node)
        self.names[start].append(name)
        self.claims[start].append(guard)

    def theorem(self, name, record, outcome):
        if outcome["status"] != "PASS":
            return
        from induction import specialize
        proof = parse(bytes.fromhex(outcome["resultCbor"]), 16)[3]
        for start in self.engine.start:
            guard = specialize(self.engine, start, record)
            if guard is not None:
                self._add(start, name, guard, [INDUCT, record, proof])

    def invariant(self, name, target, outcome):
        if outcome["status"] != "PASS" or target[0] or len(target[1]) != 1:
            return
        violation = target[1][0]
        if not comparison(self.engine, violation) or violation[1] == 0:
            return
        guard = negate(violation)
        for raw, kind, proof in parse(bytes.fromhex(outcome["violation"]["resultCbor"]), 2)[5]:
            start = make_state(raw)
            if kind == 5:
                node = [CONSERVE, guard]
            elif kind == 1:
                node = [CLOSED, guard, proof]
            elif kind == 9:
                # The local certificate references a compact subset of our DAG.
                ids = self.identities[start, cbor(proof)]
                node = [DERIVE, guard, remap(proof[1], ids)]
            else:
                continue
            self._add(start, name, guard, node)

    def explain(self, model, start, proof, steps, target, conditions, linear_text):
        ids = self.identities[start, cbor(proof)]
        names = [self.names[start][i] for i in ids.values()]
        indices = sorted({i for row in proof[1] for tag, i, _, _ in row if tag == GOAL})
        texts = [next(text for guard, text in conditions if guard == target[1][i]) for i in indices]
        involved = set()
        for step, name in zip(steps, names):
            step["name"] = name
            _, op, left, right = step["conclusion"]
            step["statement"] = f"{linear_text(left)} {COMPARISONS[op]} {linear_text(right)}"
            if step["kind"] == "closure":
                involved.update(self.engine.count)
            elif step["kind"] in ("induction", "conservation"):
                involved.update(c for expr in (left, right) for c, _ in expr[2])
        return {"premises": names, "steps": steps, "targetConditions": texts,
                "initialCounters": {n: start[2][self.engine.counter_id[c.id]] for n, c in model.counters.items()
                                    if c.id in involved},
                "rules": list(model.rules)}

    def strategy(self, guards, allowed):
        if not self.nodes or not any(g[0] == 7 for g in guards):
            return None

        def derive(start, remaining):
            usage = dict(states=0, checks=0, ruleBindingsTested=0, targetBindingsTested=0)
            candidate = self.candidate(start, guards, allowed, remaining)
            if candidate is None:
                return None, usage
            proof, usage["states"], usage["checks"] = candidate
            return (9, proof), usage
        return derive

    def candidate(self, start, guards, allowed, remaining):
        indices = self.index.get(start)
        if not indices or not any(g[0] == 7 for g in guards):
            return None
        if allowed is not None and any(name not in indices for name in allowed):
            return None
        chosen = [indices[name] for name in allowed] if allowed is not None else list(indices.values())
        claims = [self.claims[start][i] for i in chosen]
        result = find_combinations(self.engine, claims, guards, remaining[2])
        if not result:
            return None
        result = remap(result, chosen)
        needed = references(result)
        nodes = self.nodes[start]
        for i in reversed(range(len(nodes))):
            if i in needed and nodes[i][0] == DERIVE:
                needed.update(references(nodes[i][2]))
        if not needed or len(needed) > MAX_NODES:
            return None
        ids = {old: new for new, old in enumerate(sorted(needed))}
        compact = []
        for index in ids:
            node = nodes[index]
            if node[0] == DERIVE:
                node = [DERIVE, node[1], remap(node[2], ids)]
            compact.append(node)
        proof = [compact, remap(result, ids)]
        states, checks = cost(self.engine, proof)
        if (states > remaining[1] or checks > remaining[2] or
                len(cbor([start, 9, proof])) > remaining[3]):
            return None
        self.identities[start, cbor(proof)] = {v: k for k, v in ids.items()}
        return proof, states, checks
