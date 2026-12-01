"""AF of a state predicate on maximal runs of the finite MolIR engine, without fairness.

A positive certificate orders the non-goal states so every edge either reaches
the goal or decreases rank. A negative one replays a goal-free prefix ending
in a deadlock, or a lasso with an explicit loop entry. No idle step is added.
"""

from functools import lru_cache

from author_symbols import read_symbols
from finite03 import Engine, cbor, make_state
from molish04 import decode_cbor, dg, pack, pack_state_query, parse, verify_query
from temporal_bindings import HISTORY_OPS
from unwritten import writer_restrictions


QUERY_TAG = "Molish.AF"
CASE_TAG = "Molish.AF.case"
STATE_LIMIT = 1024
BYTE_LIMIT = 65536
QUANTIFIER = "all-initials-all-maximal-runs"
PROOF_FIELDS = {"kind", "certificateBytes", "rankedStates", "loopStart", "events"}


class _Limit(Exception):
    """Exhausted a search resource; carries no conclusion about the property."""


def _search(engine, start, target, forbidden, limit):
    used = 0
    order = []
    done = set()
    goal_states = set()
    path = {}
    stack = []
    events = []
    visited = 0

    def charge():
        nonlocal used
        if used >= limit:
            raise _Limit("check limit")
        used += 1

    def successors(state):
        for rid, (sorts, _, _) in sorted(engine.rules.items()):
            for binding in engine.domain_bindings(sorts):
                charge()
                step = engine.step(state, rid, binding, forbidden)
                if step is not None:
                    yield step[0], [rid, list(binding)]

    def enter(state):
        nonlocal visited
        if visited >= STATE_LIMIT:
            raise _Limit("state limit")
        visited += 1
        charge()
        for binding in engine.domain_bindings(target[0]):
            charge()
            if engine.guards(state, target[1], binding):
                goal_states.add(state)
                return
        path[state] = len(stack)
        stack.append([state, successors(state), False])

    try:
        enter(start)
        while stack:
            frame = stack[-1]
            successor = next(frame[1], None)
            if successor is None:
                state, _, has_successor = frame
                if not has_successor:
                    return "deadlock", events, used, visited
                stack.pop()
                del path[state]
                done.add(state)
                order.append(state)
                if stack:
                    events.pop()
                continue
            frame[2] = True
            state, event = successor
            if state in path:
                return "cycle", [events + [event], path[state]], used, visited
            if state not in done and state not in goal_states:
                enter(state)
                if state in path:
                    events.append(event)
        return "rank", order, used, visited
    except _Limit as stop:
        return "unknown", str(stop), used, visited


def verify_must_reach(package, query, certificate, case_id=None):
    """Independently verify a case against the original bytes and return its verdict.

    case_id, when supplied, binds callers to the requested initial state.
    It can be a 32-byte digest or its lowercase hexadecimal representation.
    """
    try:
        return _verify(package, query, certificate, case_id)
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError("malformed must-reach certificate or query") from error


def _state_property(package, query):
    tag, version, name, predicate_query = decode_cbor(query)
    if (tag, version) != (QUERY_TAG, 1) or not isinstance(name, str) or not name:
        raise ValueError("must-reach query envelope")
    _, quantifier, target, forbidden, limits = verify_query(package, predicate_query)
    if quantifier != 1 or any(g[0] in HISTORY_OPS for g in target[1]):
        raise ValueError("must-reach requires a state predicate on all initial cases")
    return name, target, forbidden, limits


def _verify(package, query, certificate, case_id):
    _, target, forbidden, limits = _state_property(package, query)
    if len(certificate) > limits[3]:
        raise ValueError("must-reach certificate byte limit")
    tag, version, query_id, initial_id, kind, data = decode_cbor(certificate)
    if (tag, version, query_id) != (CASE_TAG, 1, dg(query)):
        raise ValueError("must-reach result binding")
    if isinstance(case_id, str):
        case_id = bytes.fromhex(case_id)
    if case_id is not None and case_id != initial_id:
        raise ValueError("must-reach initial case binding")
    engine = Engine(parse(parse(package, 0)[0], 0, 3))
    writer_restrictions(engine, forbidden)
    start = next((s for s in engine.start if dg(cbor(s)) == initial_id), None)
    if start is None:
        raise ValueError("unknown must-reach initial case")

    @lru_cache(maxsize=None)
    def goal(state):
        return any(engine.guards(state, target[1], binding) for binding in engine.domain_bindings(target[0]))

    if kind == "rank":
        if not isinstance(data, list) or len(data) > limits[1]:
            raise ValueError("must-reach rank table")
        earlier = set()
        for raw in data:
            state = make_state(raw)
            if len(raw) != 3 or not engine.valid(state) or state in earlier or goal(state):
                raise ValueError("invalid or duplicate non-goal state in rank table")
            has_edge = False
            for successor, _ in engine.edges(state, forbidden):
                has_edge = True
                if successor not in earlier and not goal(successor):
                    raise ValueError("must-reach rank does not decrease")
            if not has_edge:
                raise ValueError("non-goal deadlock in must-reach rank table")
            earlier.add(state)
        if not goal(start) and start not in earlier:
            raise ValueError("initial state missing from must-reach rank table")
        return "YES"

    if kind not in ("cycle", "deadlock"):
        raise ValueError("unknown must-reach proof kind")
    events, loop = data if kind == "cycle" else (data, None)
    if (not isinstance(events, list) or len(events) > limits[1] or
            kind == "cycle" and (type(loop) is not int or not 0 <= loop < len(events))):
        raise ValueError("invalid must-reach counterexample")
    path = [start]
    for rid, binding in events:
        if type(rid) is not int or not isinstance(binding, list) or rid not in engine.rules:
            raise ValueError("invalid must-reach event")
        step = engine.step(path[-1], rid, binding, forbidden)
        if step is None:
            raise ValueError("must-reach event is disabled")
        path.append(step[0])
    if any(goal(state) for state in path):
        raise ValueError("counterexample visits its goal")
    if kind == "cycle" and path[-1] != path[loop]:
        raise ValueError("must-reach loop does not close")
    if kind == "deadlock" and next(engine.edges(path[-1], forbidden), None) is not None:
        raise ValueError("must-reach endpoint is not a deadlock")
    return "NO"


def _event_renderer(package):
    core = parse(parse(package, 0)[0], 0, 3)
    labels = {row[0]: row[2] for row in core[0][0]}
    _, symbols = read_symbols(package)
    variants = {variant[0]: (name, variant[1] if len(variant) == 2 else None)
                for name, _, rules in symbols["rules"] for variant in rules}

    def render(rid, binding):
        name, terms = variants[rid]
        args = binding if terms is None else [binding[i] if variable else i for variable, i in terms]
        return {"rule": name, "binding": [labels[i] for i in args]}

    return render


def _case_details(kind, data, byte_count, render):
    details = {"kind": kind, "certificateBytes": byte_count}
    if kind == "rank":
        details["rankedStates"] = len(data)
    else:
        events = data
        if kind == "cycle":
            events, details["loopStart"] = data
        details["events"] = [render(rid, binding) for rid, binding in events]
    return details


def verify_must_reach_report(package, report):
    """Recompute the all-initial verdict from the supplied cases and property bytes."""
    if report["modelDigest"] != dg(package).hex():
        raise ValueError("must-reach report model binding")
    engine = Engine(parse(parse(package, 0)[0], 0, 3))
    query = bytes.fromhex(report["queryCbor"])
    name, _, _, _ = _state_property(package, query)
    if report.get("target") != name or report.get("quantifier") != QUANTIFIER or report.get("fairness") != "none":
        raise ValueError("must-reach report property description")
    render = _event_renderer(package)
    expected = {dg(cbor(state)).hex() for state in engine.start}
    statuses = set()
    for case in report["cases"]:
        key = case["caseId"]
        if key not in expected:
            raise ValueError("unexpected or duplicate must-reach initial case")
        expected.remove(key)
        verdict = "UNKNOWN"
        details = {}
        if "resultCbor" in case:
            if "stop" in case:
                raise ValueError("must-reach proved case has a stop reason")
            certificate = bytes.fromhex(case["resultCbor"])
            verdict = verify_must_reach(package, query, certificate, key)
            kind, data = decode_cbor(certificate)[-2:]
            details = _case_details(kind, data, len(certificate), render)
        if (PROOF_FIELDS.intersection(case) != details.keys() or
                any(type(case[k]) is not type(value) or case[k] != value for k, value in details.items())):
            raise ValueError("must-reach displayed proof disagrees with its certificate")
        if verdict != case["verdict"]:
            raise ValueError("must-reach case verdict disagrees with its proof")
        statuses.add(verdict)
    if expected or report["complete"] is not ("UNKNOWN" not in statuses):
        raise ValueError("must-reach report initial coverage")
    verdict = "NO" if "NO" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "YES"
    if report["verdict"] != verdict:
        raise ValueError("must-reach aggregate disagrees with its proofs")
    return verdict


def must_reach(model, package, engine, name, *, budget=100_000, max_checks=100_000, max_initials=None):
    if name not in model.queries:
        raise ValueError(f"unknown must-reach query {name}")
    target, disabled = model.queries[name]
    if any(g[0] in HISTORY_OPS for g in target[1]):
        raise ValueError(f"{name}: --must-reach requires a current-state goal")
    max_initials = len(engine.start) if max_initials is None else max_initials
    if any(type(n) is not int or not 1 <= n < 2**32 for n in (max_initials, budget, max_checks)):
        raise ValueError("must-reach budgets must be positive 32-bit integers")
    forbidden = model.forbidden(disabled)
    inner = pack_state_query(dg(parse(package, 0)[0]), 1, target, forbidden,
                             [max_initials, STATE_LIMIT, max_checks, BYTE_LIMIT])
    query = cbor([QUERY_TAG, 1, name, pack(1, [dg(package), inner])])
    render = _event_renderer(package)
    report = {"target": name, "quantifier": QUANTIFIER, "fairness": "none",
              "modelDigest": dg(package).hex(), "queryCbor": query.hex(), "budget": budget,
              "checks": 0, "cases": []}
    for index, start in enumerate(engine.start):
        initial_id = dg(cbor(start))
        remaining = budget - report["checks"]
        case = {"caseId": initial_id.hex(), "verdict": "UNKNOWN", "checks": 0, "states": 0}
        report["cases"].append(case)
        if index >= max_initials or not remaining:
            case["stop"] = "initial limit" if index >= max_initials else "analysis budget"
            continue
        kind, data, checks, states = _search(engine, start, target, forbidden, min(remaining, max_checks))
        report["checks"] += checks
        case.update(checks=checks, states=states)
        if kind == "unknown":
            case["stop"] = "analysis budget" if data == "check limit" and checks == remaining else data
            continue
        certificate = cbor([CASE_TAG, 1, dg(query), initial_id, kind, data])
        if len(certificate) > BYTE_LIMIT:
            case["stop"] = "case byte limit"
            continue
        case.update(_case_details(kind, data, len(certificate), render),
                    verdict="YES" if kind == "rank" else "NO", resultCbor=certificate.hex())
    statuses = {case["verdict"] for case in report["cases"]}
    report["complete"] = "UNKNOWN" not in statuses
    report["verdict"] = "NO" if "NO" in statuses else "UNKNOWN" if "UNKNOWN" in statuses else "YES"
    verify_must_reach_report(package, report)
    return report


def must_reach_lines(report):
    yield f"must-reach {report['target']}: {report['verdict']} (all maximal runs, no fairness)"
    for case in report["cases"]:
        details = case.get("stop", case.get("kind"))
        if "events" in case:
            steps = [e["rule"] + ("(" + ", ".join(e["binding"]) + ")" if e["binding"] else "")
                     for e in case["events"]]
            details += " " + (" -> ".join(steps) if steps else "in the initial state")
            if "loopStart" in case:
                details += f" (returns to state after {case['loopStart']} steps)"
        yield f"  {case['caseId']}: {case['verdict']} ({details})"
