"""Check exact affine differences indexed by a finite controller state."""

from collections import Counter, deque

from induction import _delta
from linear_proof import comparison as valid_comparison

MAX_U32 = 2**32 - 1


def _require(test, message):
    if not test:
        raise ValueError("NUMERIC_" + message)


def _slot(engine, guard):
    return (isinstance(guard, list) and len(guard) == 3 and guard[0] == 0 and type(guard[1]) is int
            and guard[1] in engine.slots and type(guard[2]) is int and guard[2] in engine.slots[guard[1]][0])


def _weights(left, right=None):
    weights = Counter()
    for expr, sign in ((left, 1), (right, -1)):
        if expr is not None:
            for key, coefficient in expr[2]:
                weights[key] += sign * coefficient
    return weights


def _value(engine, start, test):
    return engine.expr(test[2], start) - engine.expr(test[3], start)


def _holds(op, value):
    return (value == 0, value != 0, value < 0, value <= 0, value > 0, value >= 0)[op]


def _transitions(engine, slot, test):
    """One projected transition per rule schema. Ignoring other guards is conservative."""
    weights = _weights(*test[2:])
    transitions = []
    for rid, (_, guards, effects) in sorted(engine.rules.items()):
        before = {g[2] for g in guards if g[0] == 0 and g[1] == slot}
        after = {e[2] for e in effects if e[0] == 0 and e[1] == slot}
        if len(before) > 1 or len(after) > 1:
            continue  # conflicting guard or simultaneous writes are never enabled
        polynomial = _delta(engine, weights, effects)
        constant = polynomial.pop(None, 0)
        delta = None if any(polynomial.values()) else constant
        transitions.append((next(iter(before), None), next(iter(after), None), delta))
    return transitions


def _phase_cost(engine, size):
    return 1 + (size + 1) * len(engine.rules)


def _infer_phase(engine, start, guard, test, budget):
    slot = guard[1]
    if _phase_cost(engine, 1) > budget:
        return None
    transitions = _transitions(engine, slot, test)
    first = start[0][engine.slot_id[slot]]
    known = {first: _value(engine, start, test)}
    queue = deque([first])
    while queue:
        current = queue.popleft()
        value = known[current]
        if abs(value) > MAX_U32 or (current == guard[2] and not _holds(test[1], value)):
            return None
        for src, dst, delta in transitions:
            if src is not None and src != current:
                continue
            if delta is None:
                return None
            dest = current if dst is None else dst
            if dest not in known:
                if _phase_cost(engine, len(known) + 1) > budget:
                    return None
                known[dest] = value + delta
                queue.append(dest)
            elif known[dest] != value + delta:
                return None
    return [[phase, int(value < 0), abs(value)] for phase, value in sorted(known.items())]


def _verify_phase(engine, start, guard, test, rows, budget):
    _require(_slot(engine, guard) and valid_comparison(engine, test), "CONDITION")
    slot, target = guard[1:]
    domain = engine.slots[slot][0]
    _require(isinstance(rows, list) and 0 < len(rows) <= len(domain), "TABLE")
    checks = _phase_cost(engine, len(rows))
    _require(checks <= budget, "BUDGET")
    values = {}
    previous = -1
    for row in rows:
        _require(isinstance(row, list) and len(row) == 3 and all(type(x) is int for x in row), "ROW")
        phase, sign, magnitude = row
        _require(phase in domain and phase > previous and sign in (0, 1)
                 and sign <= magnitude <= MAX_U32, "ROW")
        previous = phase
        values[phase] = -magnitude if sign else magnitude
    first = start[0][engine.slot_id[slot]]
    _require(values.get(first) == _value(engine, start, test), "BASE")
    _require(target not in values or _holds(test[1], values[target]), "CONCLUSION")
    for src, dst, delta in _transitions(engine, slot, test):
        for phase, value in values.items():
            if src is not None and src != phase:
                continue
            _require(delta is not None and values.get(phase if dst is None else dst) == value + delta, "STEP")
    return {"kind": "phase", "checks": checks, "slotId": slot, "triggerPhase": target,
            "phaseValues": [[phase, value] for phase, value in values.items()],
            "triggerInProjection": target in values, "rules": sorted(engine.rules)}
