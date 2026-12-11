"""Deterministic, budgeted search for MolIR's explicit finite initial states."""

from collections import deque
from heapq import merge
from itertools import product
from math import prod

from capacity_bound import capacity_checks, find_capacity_bound
from conservation import counter_disequality, preserving_rules
from count_bound import count_bound_checks, find_count_bound, required_members
from count_witness import count_witness
from finite import cbor, closure_checks_per_state, match_terms
from key_conflict import key_conflicts
from member_symmetry import member_state_key
from proof_chain import find_chain
from transfer_witness import transfer_plan
from unwritten import WriterIndex, writer_restrictions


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
            fixed = match_terms(terms, args, self.indices)
            if fixed is not None:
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


def prefer_terminal_closure(engine, start, target, forbid, count_case, checks):
    """When every rule is disabled, keep the smaller equally affordable v1.0 closure."""
    if engine.rules.keys() - {ban[1] for ban in forbid if ban[0] == 0}:
        return False
    return (closure_checks_per_state(engine, target) <= checks
            and len(cbor([start, 1, [start]])) <= len(cbor(count_case)))


def bounded(engine, quantifier, target, limits, forbid=(), *, stats=None, compact=False, case_initial=None,
            all_initials=False, local_case=None, required_initials=0):
    used = [0, 0, 0, 0]
    usage_at_start = []
    cases = []
    plans = None
    goal_plan = None
    unwritten = []
    chain_targets = []
    conflict = None
    conservation_targets = []
    preserved = {}
    conservation_checks = 1 + len(engine.rules)
    writers = None
    count_writers = None
    count_targets = []
    if compact:
        binders, guards = target
        if case_initial is None:
            count_targets = [(i, g, n) for i, g in enumerate(guards) if (n := required_members(g)) is not None]
        conflict = next(key_conflicts(engine, binders, enumerate(guards)), None)
        conservation_targets = [(i, guard) for i, guard in enumerate(guards) if counter_disequality(engine, guard)]
        if (conflict is not None or conservation_targets) and forbid:
            writer_restrictions(engine, forbid)
    tested = 0
    goals_tested = 0
    equivalent_skips = 0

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
            if equivalent_skips:
                stats["equivalentSuccessorsSkipped"] = equivalent_skips
            if all_initials or required_initials:
                stats["coverageStop"] = stop
            if all_initials:
                snapshots = usage_at_start + [used] * (len(engine.start) + 1 - len(usage_at_start))
                stats["initialUsage"] = [
                    {"states": b[1] - a[1], "checks": b[2] - a[2], "caseBytes": b[3] - a[3]}
                    for a, b in zip(snapshots, snapshots[1:])
                ]
        covered = len(cases) == len(engine.start)
        kinds = {int(case[1] != 0) for case in cases}
        if (quantifier == 0 and 0 in kinds) or (quantifier == 1 and covered and kinds == {0}):
            verdict = 0
        elif (quantifier == 1 and 1 in kinds) or (quantifier == 0 and covered and kinds == {1}):
            verdict = 1
        else:
            verdict = 2
        # A partial decisive result keeps its existing wire representation. The
        # optional coverage report records the later stop while seeking more cases.
        wire_stop = 1 if not covered and quantifier in kinds else stop
        return [verdict, int(covered), wire_stop, cases]

    def match(state):
        nonlocal goals_tested, goal_plan
        if goal_plan is None:
            goal_plan = RuleBindings(engine, *target)
        consumed = 0
        for rank, binding in goal_plan.candidates(state):
            if not spend(2, rank + 1 - consumed):
                return False, None
            consumed = rank + 1
            goals_tested += 1
            if engine.guards(state, target[1], binding):
                return True, list(binding)
        return spend(2, goal_plan.size - consumed), None

    def search(start):
        nonlocal tested, goals_tested, plans, writers, count_writers, equivalent_skips
        if conflict is not None:
            case = [start, 4, conflict[0]]
            if len(cbor(case)) <= limits[3] - used[3]:
                if not spend(2):
                    return None, 4
                return case, 0
        if conservation_targets and conservation_checks <= limits[2] - used[2]:
            for index, (_, _, left, right) in conservation_targets:
                if engine.expr(left, start) != engine.expr(right, start):
                    continue
                case = [start, 5, index]
                if len(cbor(case)) > limits[3] - used[3]:
                    continue
                if index not in preserved:
                    preserved[index] = preserving_rules(engine, left, right) is not None
                if preserved[index]:
                    spend(2, conservation_checks)
                    return case, 0
        if compact and writers is None:
            writers = WriterIndex(engine, forbid)
            for i, guard in enumerate(target[1]):
                atom = writers.atom(guard, {})
                if atom is not None:
                    targets = unwritten if next(writers.writers(atom), None) is None else chain_targets
                    targets.append((i, atom))
        for index, guard in unwritten:
            if not engine.guards(start, [guard], ()):
                if not spend(2):
                    return None, 4
                return [start, 2, index], 0
        if chain_targets:
            proof = find_chain(writers, start, chain_targets, limits[2] - used[2], limits[3] - used[3])
            if proof is not None:
                if not spend(2, len(proof)):
                    return None, 4
                return [start, 3, proof], 0
        if count_targets:
            if count_writers is None:
                count_writers = WriterIndex(engine, forbid, signed=True)
            checks_left, bytes_left = limits[2] - used[2], limits[3] - used[3]
            proof = find_count_bound(count_writers, start, count_targets, checks_left, bytes_left)
            case = None
            if proof is not None:
                case = [start, 7, proof]
                checks = count_bound_checks(proof[1])
            else:
                proof = find_capacity_bound(engine, start, count_targets, checks_left, bytes_left)
                if proof is not None:
                    case = [start, 8, proof]
                    checks = capacity_checks(engine, proof)
            if case is not None and not prefer_terminal_closure(engine, start, target, forbid, case, checks):
                spend(2, checks)
                return case, 0
        if compact and case_initial is None:
            # Prefer a direct contradiction or a single preserved sum to a table
            # of controller values or a whole quotient graph. The root is paid for.
            from arithmetic_v2 import numeric_case
            from population_symmetry import population_case
            remaining = [limit - charged for limit, charged in zip(limits, used)]
            remaining[1] += 1
            usage = {}
            candidate = numeric_case(engine, start, target, forbid, remaining)
            if candidate is None:
                candidate = population_case(engine, start, target, forbid, remaining, usage=usage)
            if candidate is not None:
                kind, proof, states, checks = candidate
                if not spend(1, states - 1) or not spend(2, checks):
                    raise ValueError("compact proof exceeded its reservation")
                tested += usage.get("rules", 0)
                goals_tested += usage.get("goals", 0)
                return [start, kind, proof], 0
        checked, binding = match(start)
        if not checked:
            return None, 4
        parents = {start: None}
        queue = deque([start])
        end = start
        key = None
        if binding is None and compact and case_initial is None:
            actions = transfer_plan(engine, start, target, forbid, limits[1] - used[1],
                                    limits[2] - used[2], limits[3] - used[3])
            if actions is not None:
                current, events = start, []
                for rid in actions:
                    spend(2)  # The plan has reserved every step and one final match.
                    tested += 1
                    update = engine.step(current, rid, [], forbid)
                    if update is None:
                        break
                    spend(1)
                    current, delta = update
                    events.append([rid, [], delta])
                else:
                    _, goal_binding = match(current)
                    case = [start, 0, [events, goal_binding]]
                    if goal_binding is not None and len(cbor(case)) <= limits[3] - used[3]:
                        return case, 0
            key = member_state_key(engine, start, target, forbid, limits[1] - used[1] + 1)
        orbits = {key(start)} if key else set()
        deferred = {}

        def admit(successor, edge):
            nonlocal end, binding
            if not spend(1):
                return 3
            parents[successor] = edge
            checked, binding = match(successor)
            if not checked:
                return 4
            if binding is None:
                queue.append(successor)
            else:
                end = successor
            return 0

        if binding is None and plans is None:
            plans = [(r, RuleBindings(engine, sorts, guards))
                     for r, (sorts, guards, _) in sorted(engine.rules.items())]
        if binding is None and count_targets and not target[0] and len(target[1]) == 1:
            _, guard, minimum = count_targets[0]
            path, states, attempts = count_witness(engine, start, guard, minimum, forbid, plans,
                                                  limits[1] - used[1], limits[2] - used[2])
            spend(1, states)
            spend(2, attempts)
            tested += attempts
            if path is not None:
                final, events = path
                _, goal_binding = match(final)
                case = [start, 0, [events, goal_binding]]
                if goal_binding is not None and len(cbor(case)) <= limits[3] - used[3]:
                    return case, 0
        while queue and binding is None:
            state = queue.popleft()
            for rule, plan in plans:
                consumed = 0
                for rank, args in plan.candidates(state):
                    if not spend(2, rank + 1 - consumed):
                        return None, 4
                    consumed = rank + 1
                    tested += 1
                    step = engine.step(state, rule, args, forbid)
                    if step is None or step[0] in parents:
                        continue
                    successor, delta = step
                    if key is not None:
                        orbit = key(successor)
                        if orbit in orbits:
                            equivalent_skips += 1
                            # One more distinct state than the remaining budget
                            # suffices to establish overflow if fallback is needed.
                            if len(deferred) <= limits[1] - used[1] and successor not in deferred:
                                deferred[successor] = (state, [rule, list(args), delta])
                            continue
                        orbits.add(orbit)
                    stop = admit(successor, (state, [rule, list(args), delta]))
                    if stop:
                        return None, stop
                    if binding is not None:
                        break
                if binding is not None:
                    break
                if not spend(2, plan.size - consumed):
                    return None, 4
            if not queue and binding is None and deferred:
                # These concrete edges were checked while expanding the
                # representatives. Admit their endpoints without recharging
                # the transitions. Further expansion uses concrete states.
                key = None
                orbits.clear()
                for successor, edge in deferred.items():
                    stop = admit(successor, edge)
                    if stop:
                        return None, stop
                    if binding is not None:
                        break
                deferred.clear()
        if binding is None:
            case = [start, 1, sorted(parents)]
        else:
            path = []
            while parents[end] is not None:
                end, event = parents[end]
                path.append(event)
            case = [start, 0, [path[::-1], binding]]
        return case, 0

    decisive = False
    for start in engine.start:
        if all_initials and stats is not None:
            usage_at_start.append(used.copy())
        if not spend(0):
            return done(2)
        case = None
        if local_case is not None:
            remaining = [limit - charged for limit, charged in zip(limits, used)]
            candidate, cost = local_case(start, remaining)
            used[1] += cost["states"]
            used[2] += cost["checks"]
            tested += cost["ruleBindingsTested"]
            goals_tested += cost["targetBindingsTested"]
            if candidate is not None:
                kind, proof = candidate
                case = [start, kind, proof]
        if case is None:
            if not spend(1):
                return done(3)
            case, stop = search(start)
        if case is None:
            return done(stop)
        if case_initial is not None:
            case[0] = case_initial(start)
        if not spend(3, len(cbor(case))):
            return done(5)
        cases.append(case)
        if len(cases) == len(engine.start):
            return done(0)
        decisive |= int(case[1] != 0) == quantifier
        if not all_initials and decisive and len(cases) >= required_initials:
            return done(1)
    raise ValueError("empty initial set")
