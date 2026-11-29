"""Deterministic, budgeted search for MolIR's explicit finite initial states."""

from collections import deque
from heapq import merge
from itertools import product
from math import prod

from finite03 import cbor


class RuleBindings:
    """Enumerate bindings for a rule or goal in their original Cartesian order."""

    def __init__(self, engine, sorts, guards):
        self.domains = [tuple(sorted(engine.sort[s])) for s in sorts]
        self.indices = [{value: i for i, value in enumerate(domain)} for domain in self.domains]
        self.size = prod(map(len, self.domains))
        self.contact = next((g for g in guards if g[0] == 2 and engine.rels[g[1]][1] == 1), None)
        self.static_rows = None
        self.static_size = self.size
        for guard in guards:
            if guard[0] != 2 or engine.rels[guard[1]][1] != 0:
                continue
            _, relation, terms = guard
            if any(var for var, _ in terms):
                rows = self.match_rows(terms, engine.static_by_relation.get(relation, ()))
            elif (relation, tuple(value for _, value in terms)) not in engine.static:
                rows = []
            else:
                continue
            size = len(rows) * self.free_size(terms)
            if size < self.static_size:
                self.static_rows, self.static_size = rows, size
            if size == 0:
                break
        if self.contact is not None:
            self.contact_free_size = self.free_size(self.contact[2])

    def free_size(self, terms):
        fixed = {i for var, i in terms if var}
        return prod(len(domain) for i, domain in enumerate(self.domains) if i not in fixed)

    def match_rows(self, terms, facts):
        rows = []
        for args in facts:
            if len(args) != len(terms):
                continue
            fixed = {}
            for (var, index), value in zip(terms, args):
                if var:
                    if value not in self.indices[index] or fixed.setdefault(index, value) != value:
                        break
                elif value != index:
                    break
            else:
                rows.append(fixed)
        return rows

    def candidates(self, state):
        rows = self.static_rows
        if self.contact is not None and self.static_size:
            _, relation, terms = self.contact
            dynamic = self.match_rows(terms, (args for rel, args in state[1] if rel == relation))
            if rows is None or len(dynamic) * self.contact_free_size < self.static_size:
                rows = dynamic
        if rows is None:
            yield from enumerate(product(*self.domains))
            return
        streams = [product(*((fixed[i],) if i in fixed else domain for i, domain in enumerate(self.domains)))
                   for fixed in rows]
        for binding in merge(*streams):
            rank = 0
            for i, value in enumerate(binding):
                rank = rank * len(self.domains[i]) + self.indices[i][value]
            yield rank, binding


def bounded(engine, quantifier, target, limits, forbid=(), *, stats=None):
    used = [0, 0, 0, 0]
    cases = []
    plans = [(r, RuleBindings(engine, sorts, guards)) for r, (sorts, guards, _) in sorted(engine.rules.items())]
    goal_plan = RuleBindings(engine, *target)
    tested = 0
    goals_tested = 0

    def spend(index, amount=1):
        if used[index] + amount > limits[index]:
            if index == 2:
                used[index] = limits[index]
            return False
        used[index] += amount
        return True

    def done(stop):
        if stats is not None:
            stats.update(checks=used[2], states=used[1], ruleBindingsTested=tested, targetBindingsTested=goals_tested)
        covered = len(cases) == len(engine.start)
        kinds = {case[1] for case in cases}
        if (quantifier == 0 and 0 in kinds) or (quantifier == 1 and covered and kinds == {0}):
            verdict = 0
        elif (quantifier == 1 and 1 in kinds) or (quantifier == 0 and covered and kinds == {1}):
            verdict = 1
        else:
            verdict = 2
        return [verdict, int(covered), stop, cases]

    def match(state):
        nonlocal goals_tested
        consumed = 0
        for rank, binding in goal_plan.candidates(state):
            if not spend(2, rank + 1 - consumed):
                return False, None
            consumed = rank + 1
            goals_tested += 1
            if engine.guards(state, target[1], binding):
                return True, list(binding)
        return spend(2, goal_plan.size - consumed), None

    for start in engine.start:
        if not spend(0):
            return done(2)
        if not spend(1):
            return done(3)
        checked, binding = match(start)
        if not checked:
            return done(4)
        parents = {start: None}
        queue = deque([start])
        end = start
        while queue and binding is None:
            state = queue.popleft()
            for rule, plan in plans:
                consumed = 0
                for rank, args in plan.candidates(state):
                    if not spend(2, rank + 1 - consumed):
                        return done(4)
                    consumed = rank + 1
                    tested += 1
                    step = engine.step(state, rule, args, forbid)
                    if step is None or step[0] in parents:
                        continue
                    if not spend(1):
                        return done(3)
                    end, delta = step
                    parents[end] = (state, [rule, list(args), delta])
                    checked, binding = match(end)
                    if not checked:
                        return done(4)
                    if binding is not None:
                        break
                    queue.append(end)
                if binding is not None:
                    break
                if not spend(2, plan.size - consumed):
                    return done(4)
        if binding is None:
            case = [start, 1, sorted(parents)]
        else:
            path = []
            while parents[end] is not None:
                end, event = parents[end]
                path.append(event)
            case = [start, 0, [path[::-1], binding]]
        if not spend(3, len(cbor(case))):
            return done(5)
        cases.append(case)
        if len(cases) == len(engine.start):
            return done(0)
        if case[1] == quantifier:
            return done(1)
    raise ValueError("empty initial set")
