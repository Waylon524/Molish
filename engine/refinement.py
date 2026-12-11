"""Finite, stuttering forward simulation with a checked coarse safety property.

A positive certificate supplies closed state sets for *both* models. The
checker enumerates only successors of submitted states, never a new search.
Negative certificates use a concrete offending path instead of a failed search.
"""

from collections import deque
from math import prod
import re

from author_counts import linear
from author_symbols import read_symbols
from conservation import valid_expression
from finite import Engine, make_state
from linear_proof import comparison
from mechanism_modules import ID, bindings
from molir import dg, pack, parse

REFINEMENT_QUERY, REFINEMENT_RESULT = 21, 22
YES, NO, UNKNOWN = range(3)


def require(value, reason):
    if not value:
        raise ValueError("refinement: " + reason)


def register_refinement(model, line, root, load):
    from author import AuthorModel
    from author_syntax import read_declarations
    match = re.fullmatch(rf"refine ({ID})\s*=\s*(\S+) preserves ({ID}) via (.+)", line)
    require(match, "expected refine NAME = coarse.path preserves INVARIANT via C=F, ...")
    name, path, guarantee, raw = match.groups()
    model.unused(name)
    key, text = load(path)
    coarse = AuthorModel()
    read_declarations(coarse, text, root / key, allow_refine=False)
    for filename, digest in coarse.import_digests.items():
        relative = ((root / key).parent / filename).relative_to(root).as_posix()
        require(model.import_digests.setdefault(relative, digest) == digest, "coarse input changed")
    require(not coarse.open_relations, "select a concrete coarse model, not an open family")
    package, engine = coarse.package()
    require(engine is not None, "select a concrete coarse model, not an open family")
    require(guarantee in coarse.invariants and guarantee not in coarse.invariant_parts,
            "expected a single coarse invariant")
    sorts, bad = coarse.invariants[guarantee]
    require(not sorts and bad and all(g[0] in (0, 7) for g in bad),
            "the coarse violation must be a ground state or counter test")
    require(not any(mode for _, mode, _ in engine.rels.values()),
            "only fixed slots and counters are allowed in the coarse state")
    values = bindings(raw, expressions=True)
    require(set(values) == coarse.counters.keys() | coarse.slots.keys(), "map every coarse field exactly once")
    slots, counters = [], []
    for field, (sid, _, labels) in coarse.slots.items():
        target = model.slots.get(values[field])
        require(target and target[2] == labels, f"slot {field} must match the ordered fine labels")
        slots.append([sid, target[0]])
    for field, counter in coarse.counters.items():
        expr = linear(values[field], model.counters, counter.unit)
        require(expr[2], f"counter {field} requires at least one fine term")
        counters.append([counter.id, expr])
    model.refinements[name] = [name, package, guarantee, bad, slots, counters]


def _slot_labels(package):
    return {sid: labels for sid, _, labels in read_symbols(package)[1]["slots"]}


def _question(package, query):
    identity, record, limits = parse(query, REFINEMENT_QUERY)
    require(identity == dg(package), "model binding")
    require(isinstance(limits, list) and len(limits) == 4 and
            all(type(n) is int and 0 < n < 2**32 for n in limits), "invalid limits")
    name, coarse_bytes, guarantee, bad, slots, counters = record
    require(isinstance(name, str) and re.fullmatch(ID, name) and
            isinstance(guarantee, str) and re.fullmatch(ID, guarantee), "invalid property name")
    fine = Engine(parse(package, 0)[0])
    coarse = Engine(parse(coarse_bytes, 0)[0])
    require(not any(mode for _, mode, _ in coarse.rels.values()), "unsupported coarse relation")
    require(isinstance(bad, list) and bad, "missing coarse property")
    for condition in bad:
        require(comparison(coarse, condition) or
                (isinstance(condition, list) and len(condition) == 3 and condition[0] == 0
                 and condition[1] in coarse.slots and condition[2] in coarse.slots[condition[1]][0]),
                "invalid coarse property")
    require([sid for sid, _ in slots] == list(coarse.slot_id) and
            [cid for cid, _ in counters] == list(coarse.counter_id), "incomplete projection")
    if slots:
        fine_labels, coarse_labels = _slot_labels(package), _slot_labels(coarse_bytes)
        for cid, fid in slots:
            require(fid in fine.slots and coarse.slots[cid][0] == fine.slots[fid][0]
                    and fine_labels[fid] == coarse_labels[cid], "wrong slot domain")
    for cid, expr in counters:
        require(valid_expression(fine, expr) and expr[0] == coarse.count[cid][0] and expr[2],
                "wrong counter unit or expression")

    def project(state):
        return (tuple(state[0][fine.slot_id[fid]] for _, fid in slots), (),
                tuple(fine.expr(expr, state) for _, expr in counters))

    return fine, coarse, bad, project, limits


class _Limit(Exception):
    pass


def _width(engine):
    # Reserve before enumeration, including bindings that fail a guard.
    return 1 + sum(prod(len(engine.sort[s]) for s in sorts) for sorts, _, _ in engine.rules.values())


def _prefix(parents, state):
    path = []
    while parents[state] is not None:
        state, step = parents[state]
        path.append(step)
    return [state, list(reversed(path))]


def _search(fine, coarse, bad, project, limits):
    initials, max_states, max_checks, _ = limits
    if any(len(engine.start) > initials for engine in (fine, coarse)):
        raise _Limit("initial limit")
    spent = states = 0
    coarse_edges = {}
    closed = []
    for engine in (coarse, fine):
        width = _width(engine)
        parents = dict.fromkeys(engine.start)
        queue = deque(parents)
        states += len(parents)
        if states > max_states:
            raise _Limit("state limit")
        while queue:
            state = queue.popleft()
            spent += width
            if spent > max_checks:
                raise _Limit("check limit")
            if engine is coarse:
                if coarse.guards(state, bad, ()):
                    return NO, ["coarse", *_prefix(parents, state)]
                coarse_edges[state] = set()
            else:
                source = project(state)
                if state in fine.start and source not in coarse.start:
                    return NO, ["initial", state, []]
            for successor, (rid, args, _) in engine.edges(state):
                if engine is coarse:
                    coarse_edges[state].add(successor)
                else:
                    target = project(successor)
                    if target != source and target not in coarse_edges[source]:
                        start, path = _prefix(parents, state)
                        return NO, ["edge", start, path + [[rid, args]]]
                if successor not in parents:
                    states += 1
                    if states > max_states:
                        raise _Limit("state limit")
                    parents[successor] = state, [rid, args]
                    queue.append(successor)
        closed.append(sorted(parents))
    return YES, closed


def _state(raw):
    require(isinstance(raw, list) and len(raw) == 3 and all(isinstance(x, list) for x in raw),
            "malformed state")
    return make_state(raw)


def _closure(engine, raw):
    require(isinstance(raw, list), "expected a state table")
    states = [_state(s) for s in raw]
    table = set(states)
    require(states == sorted(table) and set(engine.start) <= table and all(map(engine.valid, states)),
            "incomplete, invalid or duplicate states")
    return table


def _check_positive(fine, coarse, bad, project, limits, proof):
    c_raw, f_raw = proof
    require(max(len(fine.start), len(coarse.start)) <= limits[0], "initial limit")
    require(len(f_raw) + len(c_raw) <= limits[1], "state limit")
    require(len(f_raw) * _width(fine) + len(c_raw) * _width(coarse) <= limits[2], "check limit")
    c_states, f_states = _closure(coarse, c_raw), _closure(fine, f_raw)
    require(all(project(s) in coarse.start for s in fine.start), "unmapped initial state")
    allowed = {}
    for state in c_states:
        require(not coarse.guards(state, bad, ()), "coarse safety violated")
        successors = {s for s, _ in coarse.edges(state)}
        require(successors <= c_states, "coarse closure not closed")
        allowed[state] = successors
    for state in f_states:
        source = project(state)
        require(source in c_states, "unmapped fine state")
        for successor, _ in fine.edges(state):
            require(successor in f_states, "fine closure not closed")
            target = project(successor)
            require(target == source or target in allowed[source], "unmatched projected edge")


def _check_negative(fine, coarse, bad, project, limits, proof):
    why, raw, path = proof
    require(why in ("coarse", "initial", "edge") and isinstance(path, list), "invalid failure kind")
    engine = coarse if why == "coarse" else fine
    state = _state(raw)
    require(state in engine.start and len(path) + 1 <= limits[1], "invalid counterexample root or length")
    cost = len(path) + (_width(coarse) if why == "edge" else 1)
    require(cost <= limits[2], "check limit")
    previous = None
    for rid, args in path:
        require(rid in engine.rules and isinstance(args, list), "invalid event")
        step = engine.step(state, rid, args)
        require(step is not None, "disabled event")
        previous, state = state, step[0]
    if why == "coarse":
        require(coarse.guards(state, bad, ()), "counterexample satisfies coarse property")
    elif why == "initial":
        require(not path and project(state) not in coarse.start, "initial projection is legal")
    else:
        require(previous is not None, "missing offending transition")
        src, dst = project(previous), project(state)
        require(coarse.valid(src) and src != dst and all(s != dst for s, _ in coarse.edges(src)),
                "transition matches a coarse step or stutters")


def verify_refinement(package, query, result):
    """Verify proposition and evidence directly, without invoking _search."""
    try:
        fine, coarse, bad, project, limits = _question(package, query)
        model_id, query_id, verdict, proof = parse(result, REFINEMENT_RESULT)
        require(model_id == dg(package) and query_id == dg(query), "certificate binding")
        require(len(result) <= limits[3], "certificate byte limit")
        if verdict == YES:
            _check_positive(fine, coarse, bad, project, limits, proof)
            return "YES"
        if verdict == NO:
            _check_negative(fine, coarse, bad, project, limits, proof)
            return "NO"
        require(verdict == UNKNOWN and proof == [], "malformed inconclusive proof")
        return "UNKNOWN"
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError("refinement: malformed certificate") from error


def check_refinement(package, record, *, max_checks=100000, max_initials=None):
    limits = [2**32 - 1 if max_initials is None else max_initials, 1024, max_checks, 65536]
    query = pack(REFINEMENT_QUERY, [dg(package), record, limits])
    problem = _question(package, query)
    detail = {}
    try:
        verdict, proof = _search(*problem)
        if verdict == YES:
            detail.update(coarseStates=len(proof[0]), fineStates=len(proof[1]))
        else:
            detail.update(reason={"coarse": "coarse property violated", "initial": "unmapped initial state",
                                  "edge": "unmatched projected transition"}[proof[0]], events=proof[2])
        if len(pack(REFINEMENT_RESULT, [dg(package), dg(query), verdict, proof])) > limits[3]:
            raise _Limit("certificate byte limit")
    except _Limit as error:
        verdict, proof, detail = UNKNOWN, [], {"reason": str(error)}
    result = pack(REFINEMENT_RESULT, [dg(package), dg(query), verdict, proof])
    checked = verify_refinement(package, query, result)
    return {"status": ("PASS", "FAIL", "UNKNOWN")[verdict], "verdict": checked,
            "coarseDigest": dg(record[1]).hex(), "property": record[2],
            "queryCbor": query.hex(), "resultCbor": result.hex(), **detail}
