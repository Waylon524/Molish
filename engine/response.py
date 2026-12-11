"""Universal event properties on finite maximal runs and infinite runs.

A bit of history suffices for response, precedence and strong until. A
certificate ranks only transitions that can prolong an unmet obligation.
The independent checker reconstructs the product in canonical BFS order, so
the positive wire format needs one integer per node and no trusted edges.
"""

import re
from collections import defaultdict, deque
from math import prod

from author import AuthorModel, NAME, event_variables, parameters, split_outer, unique
from author_eventual import _event_renderer
from author_symbols import read_symbols
from event_preconditions import validate_preconditions
from finite import Engine, cbor, closure_checks_per_state
from molir import dg, pack, parse
from temporal_bindings import BindingSelector, ground_selector
from unwritten import writer_restrictions

PROPERTY_QUERY, PROPERTY_RESULT = 19, 20
OPERATORS = ("leads_to", "precedes", "until", "infinitely_often")


def _require(condition, message):
    if not condition:
        raise ValueError(f"property: {message}")


def parse_property(model, name, params, body):
    params = parameters(params) if not isinstance(params, dict) else params
    env, binders = model.parameter_env(params)
    text, sep, bans = body.partition(" without ")
    forbidden = [model.intervention(b)[1] for b in split_outer(bans, ",")] if sep else []

    def event(raw):
        pattern = model.event_pattern(raw.strip().removeprefix("occurs "), env)
        _require(event_variables(pattern) == set(range(len(binders))),
                 "each event must use all property parameters")
        return [0, pattern]

    def condition(raw):
        return [1, unique([g for part in split_outer(raw, "&") for g, _ in model.state_conditions(part, env)])]

    match = re.fullmatch(r"always\s*\(\s*(.+?)\s+implies\s+eventually\s+(.+?)\s*\)", text)
    if match:
        operator, atoms = "leads_to", [event(match[1]), event(match[2])]
    elif text.startswith("infinitely_often "):
        operator, atoms = "infinitely_often", [event(text[17:])]
    else:
        match = re.fullmatch(r"(.+?)\s+(leads_to|precedes|until)\s+(.+)", text)
        _require(match, "expected always (... implies eventually ...), leads_to, precedes, until or infinitely_often")
        left, operator, right = match.groups()
        if operator == "until":
            atoms = [condition(left), event(right) if right.startswith("occurs ") else condition(right)]
        else:
            atoms = [event(left), event(right)]
    return [name, operator, list(params), binders, atoms, forbidden]


def _compile(package, record):
    name, operator, params, binders, atoms, bans = record
    _, symbols = read_symbols(package)
    model = AuthorModel()
    for origin, formal, variants in symbols["rules"]:
        identity = [[1, i] for i in range(len(formal))]
        for v in variants:
            model.compiled_rules[v[0]] = (origin, v[1] if len(v) == 2 else identity)
    forbidden = []
    for item in bans:
        if item[0] == 1:
            forbidden.append(item)
        else:
            if item[0] == 3:
                item = [3, item[1], [[0, n] for n in item[2]]]
            forbidden.extend(model.rule_selectors(item))
    terms = [[op, unique(model.rule_selectors(data)) if op == 0 else data] for op, data in atoms]
    return [name, operator, params, binders, terms, unique(forbidden)]


def _validate(engine, question, limits):
    name, op, params, binders, atoms, forbid = question
    _require(isinstance(limits, list) and len(limits) == 4 and
             all(type(i) is int and 0 < i < 2**32 for i in limits), "expected positive 32-bit limits")
    _require(isinstance(name, str) and re.fullmatch(NAME, name) and op in OPERATORS, "invalid name or operator")
    _require(isinstance(params, list) and isinstance(binders, list) and len(set(params)) == len(params) == len(binders)
             and all(isinstance(p, str) and re.fullmatch(NAME, p) for p in params)
             and all(type(s) is int and s in engine.sort for s in binders), "invalid parameter domains")
    _require(isinstance(atoms, list) and len(atoms) == (1 if op == "infinitely_often" else 2), "invalid operands")
    for i, (kind, data) in enumerate(atoms):
        if kind == 1 and op == "until":
            validate_preconditions(engine, binders, data, None)
        else:
            _require(kind == 0 and (op != "until" or i == 1), "expected an event")
            selector = BindingSelector.read(engine, binders, data)
            _require(not data or selector.parameters == tuple(range(len(params))), "event parameters differ")
    _require(isinstance(forbid, list) and all(b[0] in (0, 1, 3) for b in forbid), "invalid interventions")
    writer_restrictions(engine, forbid)


class _Monitor:
    def __init__(self, engine, question, binding):
        self.engine, self.binding = engine, binding
        _, self.op, _, _, atoms, self.forbid = question
        self.atoms = [(kind, data if kind else ground_selector(data, binding)) for kind, data in atoms]
        self.triggered = False

    def test(self, i, state, event):
        kind, data = self.atoms[i]
        if kind:
            return self.engine.guards(state, data, self.binding)
        return event is not None and ([0, event[0]] in data or [3, *event] in data)

    def fails_at_deadlock(self, node):
        s, bit = node
        return (self.op == "infinitely_often" or self.op == "leads_to" and bit
                or self.op == "until" and not bit and not self.test(1, s, None))

    def advance(self, node, successor, event):
        """Return next node, whether progress is owed, and any immediate violation."""
        s, bit = node
        a = self.test(0, s, event)
        if self.op == "infinitely_often":
            return (successor, False), not a, False
        b = self.test(1, s, event)
        if self.op == "leads_to":
            self.triggered |= a
            return (successor, a or (bit and not b)), bit and not b, False
        if self.op == "precedes":
            self.triggered |= b
            return (successor, bit or a), False, b and not bit
        done = bit or b
        return (successor, done), not done, not done and not a


class _Limit(Exception):
    pass


def _path(parents, node):
    events = []
    while parents[node]:
        node, event = parents[node]
        events.append(event)
    return events[::-1]


def _search(monitor, start, capacity):
    """Derive ranks by stripping sinks from the subgraph of outstanding debt."""
    root = (start, False)
    parents, queue = {root: None}, deque([root])
    owed, previous = defaultdict(list), defaultdict(list)
    while queue:
        if len(parents) > capacity:
            raise _Limit
        node = queue.popleft()
        enabled = False
        for successor, (rid, args, _) in monitor.engine.edges(node[0], monitor.forbid):
            enabled = True
            event = [rid, args]
            nxt, debt, bad = monitor.advance(node, successor, event)
            if bad:
                return None, ["prefix", _path(parents, node) + [event], 0]
            if nxt not in parents:
                if len(parents) == capacity:
                    raise _Limit
                parents[nxt] = node, event
                queue.append(nxt)
            if debt:
                owed[node].append((nxt, event))
                previous[nxt].append(node)
        if not enabled and monitor.fails_at_deadlock(node):
            return None, ["deadlock", _path(parents, node), 0]
    degree = {node: len(owed[node]) for node in parents}
    ranks = dict.fromkeys(parents, 0)
    queue.extend(node for node in parents if not degree[node])
    while queue:
        node = queue.popleft()
        for src in previous[node]:
            ranks[src] = max(ranks[src], ranks[node] + 1)
            degree[src] -= 1
            if not degree[src]:
                queue.append(src)
    node = next((n for n in parents if degree[n]), None)
    if node is None:
        return list(ranks.values()), None
    events = _path(parents, node)
    seen = {}
    while node not in seen:
        seen[node] = len(events)
        node, event = next((n, e) for n, e in owed[node] if degree[n])
        events.append(event)
    return None, ["cycle", events, seen[node]]


def _verify_rank(monitor, start, ranks):
    _require(isinstance(ranks, list) and ranks and all(type(n) is int and n < len(ranks) for n in ranks),
             "invalid ranks")
    root = (start, False)
    ids, nodes = {root: 0}, [root]
    for i, node in enumerate(nodes):
        enabled = False
        for successor, (rid, args, _) in monitor.engine.edges(node[0], monitor.forbid):
            enabled = True
            nxt, debt, bad = monitor.advance(node, successor, [rid, args])
            _require(not bad, "violating transition")
            if nxt not in ids:
                _require(len(nodes) < len(ranks), "missing successor rank")
                ids[nxt] = len(nodes)
                nodes.append(nxt)
            _require(not debt or ranks[i] > ranks[ids[nxt]], "rank does not decrease")
        _require(enabled or not monitor.fails_at_deadlock(node), "violating deadlock")
    _require(len(nodes) == len(ranks), "unreachable rank")


def _verify_trace(monitor, start, trace, capacity):
    kind, events, loop = trace
    _require(kind in ("deadlock", "prefix", "cycle") and isinstance(events, list)
             and len(events) <= 2 * capacity and type(loop) is int
             and (loop < len(events) if kind == "cycle" else loop == 0), "invalid counterexample")
    node = (start, False)
    seen, violated = set(), False
    for i, event in enumerate(events):
        if i == loop:
            entry = node
        seen.add(node)
        rid, args = event
        _require(type(rid) is int and rid in monitor.engine.rules and isinstance(args, list)
                 and all(type(a) is int for a in args), "invalid event")
        step = monitor.engine.step(node[0], rid, args, monitor.forbid)
        _require(step, "disabled event")
        node, debt, violated = monitor.advance(node, step[0], event)
        _require(not violated or kind == "prefix" and i == len(events) - 1, "invalid bad prefix")
        _require(kind != "cycle" or i < loop or debt, "loop discharges obligation")
    if kind == "cycle":
        _require(entry == node, "loop does not close")
    elif kind == "deadlock":
        seen.add(node)
        _require(monitor.fails_at_deadlock(node)
                 and next(monitor.engine.edges(node[0], monitor.forbid), None) is None, "not a violating deadlock")
    else:
        _require(violated, "no violating transition")
    _require(len(seen) <= capacity, "counterexample exceeds limits")


def _verdict(rows):
    return "NO" if "NO" in rows else "UNKNOWN" if "UNKNOWN" in rows else "YES"


def _capacity(engine, limits):
    return min(limits[1], limits[2] // closure_checks_per_state(engine, [[]]))


def check_property(package, engine, record, *, max_checks=100000, max_initials=None,
                   max_states=1024, max_bytes=65536):
    question = _compile(package, record)
    limits = [len(engine.start) if max_initials is None else max_initials, max_states, max_checks, max_bytes]
    _validate(engine, question, limits)
    query = pack(PROPERTY_QUERY, [dg(package), question, limits])
    rows = []
    for i, start in enumerate(engine.start):
        proofs = []
        capacity = _capacity(engine, limits)
        try:
            if i >= limits[0]:
                raise _Limit
            for binding in engine.domain_bindings(question[3]):
                ranks, trace = _search(_Monitor(engine, question, binding), start, capacity)
                if trace:
                    row = ["NO", [list(binding), trace]]
                    break
                capacity -= len(ranks)
                proofs.append(ranks)
            else:
                row = ["YES", proofs]
            if len(cbor(row)) > max_bytes:
                raise _Limit
        except _Limit:
            row = ["UNKNOWN", []]
        rows.append(row)
    result = pack(PROPERTY_RESULT, [dg(query), _verdict([r[0] for r in rows]), rows])
    return property_report(package, query, result)


def verify_property(package, query, result):
    return property_report(package, query, result)["verdict"]


def property_report(package, query, result):
    """Verify both envelopes independently of search and reconstruct all JSON fields."""
    try:
        return _report(package, query, result)
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError("malformed property certificate or query") from error


def _report(package, query, result):
    digest, question, limits = parse(query, PROPERTY_QUERY)
    qid, verdict, rows = parse(result, PROPERTY_RESULT)
    _require(digest == dg(package) and qid == dg(query), "model or query digest mismatch")
    core = parse(package, 0)[0]
    engine = Engine(core)
    _validate(engine, question, limits)
    name, op, params, binders, _, _ = question
    _require(isinstance(rows, list) and len(rows) == len(engine.start), "initial coverage")
    _require(verdict == _verdict([r[0] for r in rows]), "inconsistent verdict")
    capacity = _capacity(engine, limits)
    nbindings = prod(len(engine.sort[s]) for s in binders)
    render = _event_renderer(package)
    labels = {e[0]: e[2] for e in core[0][0]}
    cases = []
    for i, (start, row) in enumerate(zip(engine.start, rows)):
        status, proof = row
        case = {"caseId": dg(cbor(start)).hex(), "verdict": status}
        cases.append(case)
        if status == "UNKNOWN":
            _require(proof == [], "unexpected unknown proof")
            continue
        _require(i < limits[0] and len(cbor(row)) <= limits[3] and isinstance(proof, list), "case limits")
        if status == "YES":
            _require(len(proof) == nbindings and sum(map(len, proof)) <= capacity, "rank coverage or budget")
            triggered = 0
            for binding, ranks in zip(engine.domain_bindings(binders), proof):
                monitor = _Monitor(engine, question, binding)
                _verify_rank(monitor, start, ranks)
                triggered += int(monitor.triggered)
            case.update(kind="rank", bindings=nbindings, rankedStates=sum(map(len, proof)))
            if op in ("leads_to", "precedes"):
                case.update(triggered=bool(triggered), triggeredBindings=triggered, vacuous=not triggered)
        else:
            _require(status == "NO", "invalid verdict")
            binding, trace = proof
            _require(isinstance(binding, list) and all(type(x) is int for x in binding)
                     and engine.binding_in_domain(binders, binding), "invalid parameter binding")
            monitor = _Monitor(engine, question, binding)
            _verify_trace(monitor, start, trace, capacity)
            kind, events, loop = trace
            case.update(kind=kind, binding={k: labels[v] for k, v in zip(params, binding)},
                        events=[render(r, b) for r, b in events])
            if kind == "cycle":
                case["loopStart"] = loop
            if op in ("leads_to", "precedes"):
                case.update(triggered=True, vacuous=False)
    report = dict(name=name, operator=op, parameters=params, fairness="none",
                  quantifier="all-initials-all-bindings-all-maximal-runs",
                  verdict=verdict, complete=all(r[0] != "UNKNOWN" for r in rows), cases=cases,
                  modelDigest=digest.hex(), queryCbor=query.hex(), resultCbor=result.hex())
    if op in ("leads_to", "precedes"):
        triggered = any(c.get("triggered") for c in cases)
        if report["complete"] or triggered:
            report.update(triggered=triggered, vacuous=not triggered)
    return report


def property_lines(name, item):
    suffix = ", vacuous" if item.get("vacuous") else ""
    yield f"property {name}: {item['verdict']} ({item['operator']}, all maximal runs, no fairness{suffix})"
    for case in item["cases"]:
        if case["verdict"] == "NO":
            path = " -> ".join(e["rule"] + "(" + ", ".join(e["binding"]) + ")" for e in case["events"])
            loop = f" from step {case['loopStart']}" if "loopStart" in case else ""
            yield f"  {case['caseId']}: {case['kind']}{loop} {path}"
