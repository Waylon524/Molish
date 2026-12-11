"""Checked slot-conditioned induction and exact congruences for MolIR counters.

All controller transitions over-approximate actual enabled steps. A proof
specifies a potential for each covered phase; the verifier checks closure
directly and never calls the function that discovered that potential.
"""

from collections import deque
from math import gcd
import re

from author_counts import comparison, linear, natural
from conservation import valid_expression
from finite import Engine, cbor, make_state
from induction import _delta
from linear_proof import comparison as valid_comparison, negate
from phase_induction import (_holds, _infer_phase, _phase_cost, _require, _slot, _value,
                             _verify_phase, _weights, MAX_U32)
from unwritten import writer_restrictions

NUMERIC_QUERY, NUMERIC_RESULT = 17, 18
PHASE, MODULO = 0, 1
MAX_BYTES = 65536
MAX_STATES = 1024


def parse_numeric(model, name, body):
    """Parse right-hand sides only. Name and declaration uniqueness belong to the caller."""
    match = re.fullmatch(r"when\s+is\(\s*(\w+)\s*,\s*(\w+)\s*\)\s+then\s+"
                         r"(.+?)\s*(==|<=|>=|!=|<|>)\s*(.+?)\s+by\s+induction", body.strip())
    if match:
        field, value, left, op, right = match.groups()
        if field not in model.slots or value not in model.slots[field][2]:
            raise ValueError(f"expected a fixed state and its enumerated value, got is({field}, {value})")
        slot, _, values = model.slots[field]
        return [name, PHASE, [0, slot, values.index(value)], comparison(op, [left, right], model.counters)]
    match = re.fullmatch(r"(.+?)\s*%\s*(\d+)\s*==\s*(\d+)(?:\s+by\s+induction)?", body.strip())
    if not match:
        raise ValueError("expected when is(Slot, value) then comparison by induction, or E % modulus == residue")
    expr = linear(match[1], model.counters)
    modulus, residue = natural(match[2]), natural(match[3])
    if not expr[2] or modulus < 2 or residue >= modulus:
        raise ValueError("modular invariant requires a counter, modulus >= 2 and 0 <= residue < modulus")
    return [name, MODULO, expr, modulus, residue]


def _validate(engine, record):
    _require(isinstance(record, list) and len(record) in (4, 5) and isinstance(record[0], str)
             and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", record[0]), "STATEMENT")
    if record[1] == PHASE:
        _require(len(record) == 4 and _slot(engine, record[2]) and valid_comparison(engine, record[3]), "PHASE")
    else:
        _require(record[1] == MODULO and len(record) == 5 and valid_expression(engine, record[2])
                 and record[2][2] and type(record[3]) is int and type(record[4]) is int
                 and 2 <= record[3] <= MAX_U32 and 0 <= record[4] < record[3], "MODULO")


def _satisfies(engine, record, state):
    if record[1] == PHASE:
        _, slot, value = record[2]
        return state[0][engine.slot_id[slot]] != value or _holds(record[3][1], _value(engine, state, record[3]))
    return engine.expr(record[2], state) % record[3] == record[4]


def _refute(engine, record, start, budget):
    """Look only for concrete violations. Exhausting this fallback proves nothing."""
    queue, seen = deque([(start, [])]), {start}
    spent = 0
    while queue and spent < budget:
        state, path = queue.popleft()
        spent += 1
        if not _satisfies(engine, record, state):
            return path, spent
        for rid, (sorts, _, _) in sorted(engine.rules.items()):
            for args in engine.domain_bindings(sorts):
                if spent >= budget:
                    return None, spent
                spent += 1
                update = engine.step(state, rid, args)
                if update is None or update[0] in seen:
                    continue
                if len(seen) >= MAX_STATES:
                    return None, spent
                seen.add(update[0])
                queue.append((update[0], path + [[rid, list(args)]]))
    return None, spent


def _check_counterexample(engine, record, start, steps):
    _require(isinstance(steps, list) and len(steps) < MAX_STATES, "TRACE")
    state = start
    for step in steps:
        _require(isinstance(step, list) and len(step) == 2 and type(step[0]) is int
                 and step[0] in engine.rules and isinstance(step[1], list), "EVENT")
        update = engine.step(state, step[0], step[1])
        _require(update is not None, "DISABLED")
        state = update[0]
    _require(not _satisfies(engine, record, state), "COUNTEREXAMPLE")
    return {"kind": "counterexample", "events": steps, "checks": len(steps) + 1}


def _checked(package, query, result):
    from molir import dg, parse
    q, r = parse(query, NUMERIC_QUERY), parse(result, NUMERIC_RESULT)
    _require(isinstance(q, list) and len(q) == 3 and isinstance(r, list) and len(r) == 4, "FORMAT")
    model_id, record, budget = q
    result_model, query_id, verdict, cases = r
    _require(model_id == dg(package) and result_model == model_id and query_id == dg(query), "BINDING")
    _require(type(budget) is int and 0 < budget <= MAX_U32 and isinstance(cases, list)
             and sum(len(cbor(row)) for row in cases) <= MAX_BYTES, "BUDGET")
    engine = Engine(parse(package, 0)[0])
    _validate(engine, record)
    _require(len(cases) <= len(engine.start) and verdict in (0, 1, 2), "COVERAGE")
    if verdict == 0:
        _require(len(cases) == len(engine.start), "COVERAGE")
    spent, details, failed = 0, [], False
    for i, case in enumerate(cases):
        _require(isinstance(case, list) and len(case) == 3 and not failed, "CASE")
        start = engine.start[i]
        cid, kind, proof = case
        _require(cid == dg(cbor(start)), "INITIAL")
        if kind == 1:
            _require(isinstance(proof, list) and len(proof) + 1 <= budget - spent, "BUDGET")
            detail = _check_counterexample(engine, record, start, proof)
            failed = True
        elif kind == 0 and record[1] == PHASE:
            detail = _verify_phase(engine, start, *record[2:], proof, budget - spent)
        elif kind == 0:
            _require(proof == [], "MODULO_FORMAT")
            detail = _verify_modulo(engine, start, *record[2:], budget - spent)
        else:
            raise ValueError("NUMERIC_KIND")
        spent += detail["checks"]
        details.append({"caseId": cid.hex(), "verdict": "NO" if failed else "YES", **detail})
    expected = 1 if failed else 0 if len(cases) == len(engine.start) else 2
    _require(expected == verdict, "VERDICT")
    return ("YES", "NO", "UNKNOWN")[verdict], details


def verify_numeric(package, query, result):
    try:
        return _checked(package, query, result)[0]
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("NUMERIC_FORMAT") from exc


def prove_numeric(package, engine, record, *, max_checks=100000, max_initials=None):
    from molir import dg, pack
    _validate(engine, record)
    _require(type(max_checks) is int and 0 < max_checks <= MAX_U32, "BUDGET")
    if max_initials is None:
        max_initials = len(engine.start)
    _require(type(max_initials) is int and max_initials > 0, "INITIAL_LIMIT")
    query = pack(NUMERIC_QUERY, [dg(package), record, max_checks])
    cases, cost, byte_count, stop = [], 0, 0, None
    for start in engine.start:
        if len(cases) >= max_initials:
            stop = "initial limit"
            break
        remaining = max_checks - cost
        kind = 0
        if record[1] == PHASE:
            proof = _infer_phase(engine, start, *record[2:], remaining)
            checks = _phase_cost(engine, len(proof)) if proof is not None else 0
        else:
            checks = 1 + len(engine.rules)
            proof = ([] if checks <= remaining and _satisfies(engine, record, start)
                     and _gcd(engine, _weights(record[2])) % record[3] == 0 else None)
        if proof is None:
            kind = 1
            proof, checks = _refute(engine, record, start, remaining)
            if proof is None:
                stop = "check limit" if checks >= remaining else "unproved induction step"
                break
        case = [dg(cbor(start)), kind, proof]
        byte_count += len(cbor(case))
        if byte_count > MAX_BYTES:
            stop = "case byte limit"
            break
        cases.append(case)
        cost += checks
        if kind == 1:
            break
    verdict = 1 if cases and cases[-1][1] == 1 else 0 if len(cases) == len(engine.start) else 2
    result = pack(NUMERIC_RESULT, [dg(package), dg(query), verdict, cases])
    answer, details = _checked(package, query, result)
    return {"kind": "phase" if record[1] == PHASE else "congruence",
            "scope": "declared-initial-states", "status": ("PASS", "FAIL", "UNKNOWN")[verdict],
            "verdict": answer, "cases": details, "checks": sum(c["checks"] for c in details),
            "complete": len(cases) == len(engine.start), "statement": record,
            **({"stop": stop} if stop else {}), "queryCbor": query.hex(), "resultCbor": result.hex()}


def _gcd(engine, weights):
    """All increments are multiples of this gcd, including variable updates."""
    d = 0
    for _, _, effects in engine.rules.values():
        for coefficient in _delta(engine, weights, effects).values():
            d = gcd(d, coefficient)
            if d == 1:
                return 1
    return d


def _verify_modulo(engine, start, expression, modulus, residue, budget):
    checks = 1 + len(engine.rules)
    _require(checks <= budget, "BUDGET")
    _require(engine.expr(expression, start) % modulus == residue, "BASE")
    _require(_gcd(engine, _weights(expression)) % modulus == 0, "STEP")
    return {"kind": "congruence", "checks": checks, "modulus": modulus,
            "initialResidue": residue, "targetResidue": residue, "rules": sorted(engine.rules)}


def _residues(engine, start, test, modulus):
    # Remove the constant terms from the signed affine form. For L == R its
    # variable part must equal R.constant - L.constant.
    constant = test[3][1] - test[2][1]
    return (_value(engine, start, test) + constant) % modulus, constant % modulus


def _candidates(engine, start, guards, checks_left):
    tests = [(i, g) for i, g in enumerate(guards) if valid_comparison(engine, g)]
    for i, g in tests:
        if g[1] != 0:
            continue
        checks = 1 + len(engine.rules)
        if checks > checks_left:
            return
        checks_left -= checks
        modulus = _gcd(engine, _weights(*g[2:]))
        if 2 <= modulus <= MAX_U32:
            first, needed = _residues(engine, start, g, modulus)
            if first != needed:
                yield 11, [i, modulus], checks
    for j, guard in enumerate(guards):
        if not _slot(engine, guard):
            continue
        for i, test in tests:
            if _phase_cost(engine, 1) > checks_left:
                return
            rows = _infer_phase(engine, start, guard, negate(test), checks_left)
            if rows is not None:
                checks = _phase_cost(engine, len(rows))
                yield 10, [j, i, rows], checks
                checks_left -= checks
            else:
                checks_left -= _phase_cost(engine, len(engine.slots[guard[1]][0]))


def numeric_case(engine, start, target, forbid, remaining):
    """Optional discovery for ordinary goals. A failed attempt never implies NO."""
    if remaining[1] < 1 or not engine.count or not any(g[0] == 7 for g in target[1]):
        return None
    for kind, proof, checks in _candidates(engine, start, target[1], remaining[2]):
        if len(cbor([start, kind, proof])) <= remaining[3]:
            return kind, proof, 1, checks
    return None


def check_numeric(engine, start, target, forbid, kind, proof, limits):
    """Validate a state-result case without recomputing candidates or doing BFS."""
    start = make_state(start)
    _require(start in engine.start, "INITIAL")
    _require(isinstance(proof, list) and len(proof) == (3 if kind == 10 else 2), "FORMAT")
    _require(limits[0] >= 1 and limits[1] >= 1 and len(cbor([start, kind, proof])) <= limits[3], "BUDGET")
    writer_restrictions(engine, forbid)
    guards = target[1]
    index = proof[1] if kind == 10 else proof[0]
    _require(type(index) is int and 0 <= index < len(guards) and valid_comparison(engine, guards[index]), "TEST")
    test = guards[index]
    if kind == 10:
        j = proof[0]
        _require(type(j) is int and 0 <= j < len(guards), "SLOT")
        detail = _verify_phase(engine, start, guards[j], negate(test), proof[2], limits[2])
        return {**detail, "guardIndex": j, "conditionIndex": index}
    modulus = proof[1]
    _require(kind == 11 and type(modulus) is int and 2 <= modulus <= MAX_U32 and test[1] == 0, "DIVISOR")
    checks = 1 + len(engine.rules)
    _require(checks <= limits[2], "BUDGET")
    first, needed = _residues(engine, start, test, modulus)
    _require(first != needed and _gcd(engine, _weights(*test[2:])) % modulus == 0, "CONGRUENCE")
    return {"kind": "congruence", "checks": checks, "conditionIndex": index, "modulus": modulus,
            "initialResidue": first, "targetResidue": needed, "rules": sorted(engine.rules)}


def discover(engine, kinds, *, max_checks=100000):
    from discovery import discover as analyze
    return analyze(engine, kinds, max_checks=max_checks)
