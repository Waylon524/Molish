"""Finite event histories scoped to one Molish query and its certificate.

Wire 0.9 queries contain [modelDigest, quantifier, target, interventions, limits].
Condition 10 counts one event selector and condition 11 matches a subsequence.
A selector is a list of [0, rule] or [3, rule, binding] alternatives.
The query deterministically defines the extra finite state needed for its proof.
"""

from operator import eq, ne, lt, le, gt, ge

from author_counts import event_count_cap
from event_preconditions import validate_preconditions
from finite03 import Engine, cbor, make_state
from member_count import OP as COUNT_MEMBERS, VERSION as MEMBER_VERSION, has_member_count, validate_member_count
from molish04 import check_closure_states, check_witness_steps, dg, pack, parse
from solver03 import bounded
from temporal_bindings import BindingSelector, EVENT_VERSION, FILTERED_COUNT, HISTORY_OPS, LATEST, uses_binding
from unwritten import writer_restrictions


VERSION = 9
BINDING_VERSION = 10
COMPARISONS = (eq, ne, lt, le, gt, ge)


def _selector(engine, records):
    if not isinstance(records, list):
        raise ValueError("TEMPORAL_SELECTOR")
    whole, instances = set(), set()
    for record in records:
        if not isinstance(record, list) or len(record) < 2:
            raise ValueError("TEMPORAL_SELECTOR")
        op, rule, *rest = record
        if type(rule) is not int or rule not in engine.rules:
            raise ValueError("TEMPORAL_SELECTOR_RULE")
        if op == 0 and not rest:
            whole.add(rule)
        elif (op == 3 and len(rest) == 1 and isinstance(rest[0], list)
              and all(type(value) is int for value in rest[0])
              and engine.binding_in_domain(engine.rules[rule][0], rest[0])):
            instances.add((rule, tuple(rest[0])))
        else:
            raise ValueError("TEMPORAL_SELECTOR_BINDING")
    return frozenset(whole), frozenset(instances)


class HistoryEngine:
    """Pair a biological state with saturating counts and subsequence cursors."""

    def __init__(self, base, target):
        self.base = base
        self.target = target
        self.monitors = []
        self.options = []
        self.caps = []
        self.condition_indices = {}
        self._guard_ids = {}
        indices = {}
        for guard in target[1]:
            op = guard[0]
            option = None
            if op == 10:
                if len(guard) != 4:
                    raise ValueError("TEMPORAL_COUNT")
                _, selector, comparison, threshold = guard
                cap = event_count_cap(comparison, threshold)
                key = (op, (self.compile_selector(selector),))
            elif op == 11:
                if len(guard) != 2 or not isinstance(guard[1], list) or len(guard[1]) < 2:
                    raise ValueError("TEMPORAL_SEQUENCE")
                steps = tuple(self.compile_selector(selector) for selector in guard[1])
                key, cap = (op, steps), len(steps)
            elif op == FILTERED_COUNT:
                if len(guard) != 5:
                    raise ValueError("TEMPORAL_FILTERED_COUNT")
                _, records, option, comparison, threshold = guard
                selector = BindingSelector.read(base, target[0], records)
                validate_preconditions(base, target[0], option, selector.parameters if records else None)
                cap = event_count_cap(comparison, threshold)
                key = (op, (selector,), cbor(option))
            elif op == LATEST:
                if (len(guard) != 3 or not isinstance(guard[1], list) or not guard[1]
                        or type(guard[2]) is not int or not 0 <= guard[2] <= len(guard[1])):
                    raise ValueError("TEMPORAL_LATEST")
                steps = tuple(BindingSelector.read(base, target[0], records) for records in guard[1])
                if len({s.parameters for s in steps if s.alternatives}) > 1:
                    raise ValueError("TEMPORAL_LATEST_PARAMETERS")
                option = guard[2]
                key, cap = (op, steps, option), 1
            elif op in range(10):
                continue
            elif op == COUNT_MEMBERS:
                validate_member_count(base, target[0], guard)
                continue
            else:
                raise ValueError("TEMPORAL_GUARD")
            if key not in indices:
                indices[key] = len(self.monitors)
                self.monitors.append(key[:2])
                self.options.append(option)
                self.caps.append(cap)
            index = indices[key]
            self.caps[index] = max(self.caps[index], cap)
            self.condition_indices[cbor(guard)] = index
            self._guard_ids[id(guard)] = index
        if not self.monitors:
            raise ValueError("TEMPORAL_TARGET")
        self.start = [self.initial(state) for state in base.start]

    def __getattr__(self, name):
        return getattr(self.base, name)

    def compile_selector(self, records):
        return _selector(self.base, records)

    # Use the ordinary rule/binding enumeration but step on the product state.
    edges = Engine.edges

    def initial(self, state):
        return state[0], state[1], state[2] + (0,) * len(self.monitors)

    def biological(self, state):
        return state[0], state[1], state[2][:len(self.base.count)]

    def history(self, state):
        return state[2][len(self.base.count):]

    def guard_index(self, guard):
        index = self._guard_ids.get(id(guard))
        if index is None:
            index = self.condition_indices[cbor(guard)]
        return index

    def condition_progress(self, state, guard, binding=()):
        index = self.guard_index(guard)
        return self.progress(index, self.history(state)[index])

    def progress(self, index, stored):
        if self.monitors[index][0] == LATEST and self.options[index] == 0:
            # For "none", a zero-initialized bit stores whether any choice has occurred.
            stored = 1 - stored
        return stored, self.caps[index]

    def sampled_events(self, index, previous, rule, binding):
        kind, selectors = self.monitors[index]
        option = self.options[index]
        if kind == FILTERED_COUNT:
            selector, = selectors
            for values in set(selector.assignments(rule, binding)):
                if self.base.guards(previous, option, dict(zip(selector.parameters, values))):
                    yield values, 1
        else:
            # A single concrete event can match several overlapping choices for
            # the same assignment. Collect them before overwriting its latest bit.
            matches = {}
            for number, selector in enumerate(selectors, 1):
                for values in selector.assignments(rule, binding):
                    matches[values] = matches.get(values, False) or option in (0, number)
            for values, desired in matches.items():
                yield values, int(desired)

    def valid(self, state):
        progress = self.history(state)
        return (len(progress) == len(self.caps)
                and all(0 <= value <= cap for value, cap in zip(progress, self.caps))
                and self.base.valid(self.biological(state)))

    def guards(self, state, conditions, binding):
        for guard in conditions:
            op = guard[0]
            if op in HISTORY_OPS:
                value, cap = self.condition_progress(state, guard, binding)
                if op in (10, FILTERED_COUNT) and not COMPARISONS[guard[-2]](value, guard[-1]):
                    return False
                if op in (11, LATEST) and value != cap:
                    return False
            elif not self.base.guards(state, [guard], binding):
                return False
        return True

    def step(self, state, rule, binding, forbid=()):
        previous = self.biological(state)
        transition = self.base.step(previous, rule, binding, forbid)
        if transition is None:
            return None
        bio, delta = transition
        progress = list(self.history(state))
        event = rule, tuple(binding)
        for i, (kind, steps) in enumerate(self.monitors):
            value = progress[i]
            if kind in (FILTERED_COUNT, LATEST):
                for _, match in self.sampled_events(i, previous, rule, binding):
                    progress[i] = match if kind == LATEST else min(self.caps[i], value + 1)
            elif value < self.caps[i]:
                whole, instances = steps[0 if kind == 10 else value]
                if rule in whole or event in instances:
                    progress[i] += 1
        # Proof events carry the original, unchanged biological delta.
        return (bio[0], bio[1], bio[2] + tuple(progress)), delta


class BoundHistoryEngine(HistoryEngine):
    """Store only assignments produced by events along this path.

    A count has one nonzero row per observed tuple. A sequence has one row per
    reached prefix and partial tuple. Variables appearing only in a later step
    are bound by that event, without expanding the earlier row over their sort.
    """

    def __init__(self, base, target):
        super().__init__(base, target)
        self.prefix_vars = []
        for _, steps in self.monitors:
            prefixes = [()]
            for selector in steps:
                prefixes.append(tuple(sorted(set(prefixes[-1]).union(selector.parameters))))
            self.prefix_vars.append(prefixes)

    def compile_selector(self, records):
        return BindingSelector.read(self.base, self.target[0], records)

    def initial(self, state):
        return (*state, ())

    def biological(self, state):
        return state[:3]

    def history(self, state):
        return state[3]

    def condition_progress(self, state, guard, binding=()):
        index = self.guard_index(guard)
        for monitor, value, values in reversed(state[3]):
            if monitor != index:
                continue
            names = self.row_parameters(index, value)
            if all(binding[i] == entity for i, entity in zip(names, values)):
                return self.progress(index, value)
        return self.progress(index, 0)

    def row_parameters(self, index, value):
        # For non-sequence monitors every nonempty selector uses the same parameters.
        return self.prefix_vars[index][value if self.monitors[index][0] == 11 else -1]

    @staticmethod
    def decode_state(raw):
        if (not isinstance(raw, list) or len(raw) != 4 or not isinstance(raw[3], list)
                or any(not isinstance(row, list) or len(row) != 3 or not isinstance(row[2], list)
                       or any(type(n) is not int for n in [*row[:2], *row[2]]) for row in raw[3])):
            raise ValueError("TEMPORAL_HISTORY_ROWS")
        return (*make_state(raw[:3]), tuple((i, n, tuple(vals)) for i, n, vals in raw[3]))

    def valid(self, state):
        rows = state[3]
        if not self.base.valid(self.biological(state)) or tuple(sorted(set(rows))) != rows:
            return False
        counts = set()
        for i, value, values in rows:
            if not 0 <= i < len(self.monitors) or not 1 <= value <= self.caps[i]:
                return False
            kind, _ = self.monitors[i]
            params = self.row_parameters(i, value)
            if not self.base.binding_in_domain([self.target[0][p] for p in params], values):
                return False
            if kind != 11:
                if (i, values) in counts:
                    return False
                counts.add((i, values))
        return True

    def step(self, state, rule, binding, forbid=()):
        previous = self.biological(state)
        transition = self.base.step(previous, rule, binding, forbid)
        if transition is None:
            return None
        bio, delta = transition
        before = state[3]
        rows = set(before)
        for i, (kind, steps) in enumerate(self.monitors):
            if kind != 11:
                counts = {values: n for monitor, n, values in before if monitor == i}
                matches = (((values, 1) for values in set(steps[0].assignments(rule, binding))) if kind == 10
                           else self.sampled_events(i, previous, rule, binding))
                for values, match in matches:
                    old = counts.get(values, 0)
                    new = match if kind == LATEST else min(self.caps[i], old + 1)
                    if new != old:
                        rows.discard((i, old, values))
                        if new:
                            rows.add((i, new, values))
                continue
            # Only prefixes reached BEFORE this event may advance on it.
            prefixes = [(0, ())] + [(n, values) for monitor, n, values in before if monitor == i and n < len(steps)]
            for n, old in prefixes:
                selector = steps[n]
                for values in selector.assignments(rule, binding):
                    joined = dict(zip(self.prefix_vars[i][n], old))
                    if all(joined.setdefault(p, val) == val for p, val in zip(selector.parameters, values)):
                        rows.add((i, n + 1, tuple(joined[p] for p in self.prefix_vars[i][n + 1])))
        return (*bio, tuple(sorted(rows))), delta


def _read_query(package, body):
    if not isinstance(body, list) or len(body) != 5 or body[0] != dg(package):
        raise ValueError("TEMPORAL_QUERY_BINDING")
    _, quantifier, target, forbid, limits = body
    if (quantifier not in (0, 1) or not isinstance(limits, list) or len(limits) != 4
            or any(type(n) is not int or not 1 <= n < 2**32 for n in limits)
            or not isinstance(target, list) or len(target) != 2
            or not isinstance(forbid, list)):
        raise ValueError("TEMPORAL_QUERY")
    core = parse(package, 0)[0]
    base = Engine(parse(core, 0, 3))
    if (not isinstance(target[0], list)
            or any(type(s) is not int or s not in base.sort for s in target[0])
            or not isinstance(target[1], list)
            or any(not isinstance(g, list) or not g or type(g[0]) is not int for g in target[1])):
        raise ValueError("TEMPORAL_TARGET")
    writer_restrictions(base, forbid)
    return (BoundHistoryEngine if uses_binding(target) else HistoryEngine)(base, target)


def _query_version(target):
    if any(g[0] in (FILTERED_COUNT, LATEST) for g in target[1]):
        return EVENT_VERSION
    if has_member_count(target):
        return MEMBER_VERSION
    return BINDING_VERSION if uses_binding(target) else VERSION


def _wire_version(blob, kind):
    for version in (EVENT_VERSION, MEMBER_VERSION, BINDING_VERSION):
        if blob.startswith(pack(kind, [], version)[:-1]):
            return version
    return VERSION


def _read_temporal_wire(package, query):
    version = _wire_version(query, 1)
    body = parse(query, 1, version)
    engine = _read_query(package, body)
    if version != _query_version(body[2]):
        raise ValueError("TEMPORAL_QUERY_VERSION")
    return version, body, engine


def verify_temporal_query(package, query):
    _, body, _ = _read_temporal_wire(package, query)
    return [dg(parse(package, 0)[0]), *body[1:]]


def solve_temporal(package, quantifier, target, forbid, limits, *, stats=None, all_initials=False, compact=False,
                   required_initials=0):
    body = [dg(package), quantifier, target, forbid, limits]
    engine = _read_query(package, body)
    version = _query_version(target)
    query = pack(1, body, version)
    from temporal_local import prove_local

    def local_case(start, remaining):
        return prove_local(engine, start, target, forbid, remaining)

    decision = bounded(engine, quantifier, target, limits, forbid, stats=stats,
                       case_initial=engine.biological, all_initials=all_initials, required_initials=required_initials,
                       local_case=local_case if compact else None)
    result_version = max(version, BINDING_VERSION) if any(case[1] == 6 for case in decision[3]) else version
    result = pack(2, [body[0], dg(query), *decision], result_version)
    return engine, query, result, decision


def _check_case(engine, query_body, case):
    start, kind, proof = case
    if kind == 6:
        from temporal_local import check_local
        return check_local(engine, make_state(start), query_body[2], query_body[3], proof, query_body[4])
    start = engine.initial(make_state(start))
    _, _, target, forbid, limits = query_body
    if kind == 0:
        if not isinstance(proof, list) or len(proof) != 2:
            raise ValueError("TEMPORAL_WITNESS")
        events, binding = proof
        if not isinstance(events, list) or len(events) >= limits[1]:
            raise ValueError("TEMPORAL_WITNESS")
        states = check_witness_steps(engine, start, events, binding, target, forbid)
        return states, events, binding
    if not isinstance(proof, list) or len(proof) > limits[1]:
        raise ValueError("TEMPORAL_CLOSURE")
    decoder = engine.decode_state if isinstance(engine, BoundHistoryEngine) else make_state
    return check_closure_states(engine, start, proof, target, forbid, decode_state=decoder)


def verify_temporal(package, query, result):
    """Rebuild all monitors from the bound query, never from search or display output."""
    version, body, engine = _read_temporal_wire(package, query)
    result_version = _wire_version(result, 2)
    payload = parse(result, 2, result_version)
    if result_version != version and (version, result_version) != (VERSION, BINDING_VERSION):
        raise ValueError("TEMPORAL_RESULT_VERSION")
    if not isinstance(payload, list) or len(payload) != 6 or payload[:2] != [dg(package), dg(query)]:
        raise ValueError("TEMPORAL_RESULT_BINDING")
    _, _, verdict, covered, stop, cases = payload
    quantifier, limits = body[1], body[4]
    initials = {dg(cbor(s)) for s in engine.base.start}
    if (not isinstance(cases, list) or len(cases) > limits[0]
            or sum(len(cbor(case)) for case in cases) > limits[3]):
        raise ValueError("TEMPORAL_PROOF_BUDGET")
    checked = {}
    outcomes = set()
    certified_states = local_checks = 0
    kinds = (0, 1, 6) if result_version >= BINDING_VERSION else (0, 1)
    for case in cases:
        if not isinstance(case, list) or len(case) != 3 or case[1] not in kinds:
            raise ValueError("TEMPORAL_CASE")
        start, kind, _ = case
        case_id = dg(cbor(start))
        if case_id not in initials or case_id in checked:
            raise ValueError("TEMPORAL_INITIAL")
        proof = _check_case(engine, body, case)
        if kind == 0:
            states, events, binding = proof
            certified_states += len(states)
            proof = states, events, verdict, binding
        elif kind == 6:
            certified_states += proof["closureSize"]
            local_checks += proof["checks"]
            if local_checks > limits[2]:
                raise ValueError("TEMPORAL_CHECK_BUDGET")
        else:
            certified_states += len(proof)
        if certified_states > limits[1]:
            raise ValueError("TEMPORAL_STATE_BUDGET")
        checked[case_id] = kind, proof
        outcomes.add(int(kind != 0))
    complete = checked.keys() == initials
    decisive, opposite = quantifier, 1 - quantifier
    expected = decisive if decisive in outcomes else opposite if complete else 2
    if (covered != int(complete) or verdict != expected or stop not in range(6)
            or (stop == 0) != complete or (stop == 1) != (not complete and decisive in outcomes)
            or (stop == 2 and len(cases) != limits[0])):
        raise ValueError("TEMPORAL_VERDICT")
    return engine, checked


def verify_temporal_case(package, query, result, case_id):
    engine, cases = verify_temporal(package, query, result)
    if case_id not in cases:
        raise ValueError("NO_TEMPORAL_CASE")
    return engine, *cases[case_id]
