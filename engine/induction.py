"""Symbolic induction for weighted counts, independent of initial values and bounds.

For E(s) >= E(s0) it suffices to prove E(s') - E(s) >= 0 per rule.
For <= reverse the sign, and for == prove both directions. Every right-hand
side and guard reads the same pre-state, so each obligation is affine.
"""

from collections import Counter
from fractions import Fraction
import re

from author_counts import COMPARISONS, linear
from conservation import valid_expression
from finite import Engine

INDUCTION_QUERY = 15
INDUCTION_RESULT = 16
DIRECTIONS = {0: (1, -1), 3: (-1,), 5: (1,)}


def parse_theorem(model, name, body):
    match = re.fullmatch(r"(.+?)\s*(==|>=|<=)\s*initial\s*\(([^()]+)\)\s+by\s+induction", body.strip())
    if not match:
        raise ValueError("expected E == initial(E) by induction (also <= or >=)")
    expression = linear(match[1], model.counters)
    if not expression[2] or linear(match[3], model.counters, expression[0]) != expression:
        raise ValueError("induction requires the same linear counter expression E on both sides of E and initial(E)")
    return [name, COMPARISONS.index(match[2]), expression]


def _validate(engine, record):
    if (not isinstance(record, list) or len(record) != 3 or not isinstance(record[0], str)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", record[0])
            or type(record[1]) is not int or record[1] not in DIRECTIONS
            or not valid_expression(engine, record[2])):
        raise ValueError("INDUCTION_STATEMENT")
    ids = [c for c, _ in record[2][2]]
    if not ids or ids != sorted(set(ids)):
        raise ValueError("INDUCTION_TERMS")


def specialize(engine, start, record):
    """Instantiate a previously checked theorem at a particular initial state."""
    _validate(engine, record)
    _, comparison, expression = record
    value = engine.expr(expression, start)
    if not 0 <= value < 2**32:
        return None  # Arithmetic is exact, but this literal would not fit MolIR.
    return [7, comparison, expression, [expression[0], value, []]]


def _add(poly, expression, scale):
    poly[None] += scale * expression[1]  # None denotes the constant coefficient.
    for counter, weight in expression[2]:
        poly[counter] += scale * weight


def _delta(engine, weights, effects):
    poly = Counter()
    for effect in effects:
        if effect[0] != 3:
            continue
        _, counter, direction, amount = effect
        if direction not in (0, 1) or not valid_expression(engine, amount):
            raise ValueError("INDUCTION_EFFECT")
        if counter in weights:
            _add(poly, amount, weights[counter] * (1 if direction == 0 else -1))
    return poly


def _hypothesis(engine, guard, reverse):
    """Return G with G >= 0 entailed by the cited guard, or None."""
    if (len(guard) != 4 or guard[0] != 7 or guard[1] not in (0, 2, 3, 4, 5)
            or reverse not in (0, 1) or (guard[1] and reverse != int(guard[1] in (2, 3)))):
        return None
    _, op, left, right = guard
    if not valid_expression(engine, left) or not valid_expression(engine, right) or left[0] != right[0]:
        raise ValueError("INDUCTION_GUARD")
    poly = Counter()
    _add(poly, left, -1 if reverse else 1)
    _add(poly, right, 1 if reverse else -1)
    if op in (2, 4):
        poly[None] -= 1  # Count expressions are integral.
    return poly


def _justified(engine, objective, guards, witness):
    """Check D >= 0 using nonnegativity or d*D = n*G + a nonnegative form."""
    if witness == []:
        return all(v >= 0 for v in objective.values())
    if not isinstance(witness, list) or len(witness) != 4 or any(type(v) is not int for v in witness):
        return False
    index, reverse, n, d = witness
    if not (0 <= index < len(guards) and 0 < n < 2**32 and 0 < d < 2**32):
        return False
    guard = _hypothesis(engine, guards[index], reverse)
    return guard is not None and all(d * objective[k] >= n * guard[k] for k in objective.keys() | guard.keys())


def _find(engine, objective, guards):
    negative = [k for k in objective if objective[k] < 0]
    if not negative:
        return []
    for index, guard in enumerate(guards):
        for reverse in (0, 1):
            form = _hypothesis(engine, guard, reverse)
            if form is None or any(form[k] >= 0 for k in negative):
                continue
            # Least multiplier covering the negative coefficients of D.
            scale = max(Fraction(objective[k], form[k]) for k in negative)
            witness = [index, reverse, scale.numerator, scale.denominator]
            if _justified(engine, objective, guards, witness):
                return witness
    return None


def _obligations(engine, record):
    _validate(engine, record)
    weights = dict(record[2][2])
    for rid, (_, guards, effects) in sorted(engine.rules.items()):
        delta = _delta(engine, weights, effects)
        yield rid, guards, [Counter({k: sign * v for k, v in delta.items()}) for sign in DIRECTIONS[record[1]]]


def _rows(engine, record):
    for rid, guards, obligations in _obligations(engine, record):
        yield [rid, *(_find(engine, objective, guards) for objective in obligations)]


def induction_proof(engine, record):
    rows = list(_rows(engine, record))
    return None if any(None in row for row in rows) else rows


def check_induction(engine, record, proof):
    """Check submitted rule obligations, without invoking discovery or reachability."""
    if not isinstance(proof, list) or len(proof) != len(engine.rules):
        raise ValueError("INDUCTION_COVERAGE")
    # Do not zip with an empty proof before validating a zero-rule theorem.
    _validate(engine, record)
    for row, (rid, guards, obligations) in zip(proof, _obligations(engine, record)):
        if (not isinstance(row, list) or len(row) != 1 + len(obligations)
                or type(row[0]) is not int or row[0] != rid):
            raise ValueError("INDUCTION_RULE")
        if not all(_justified(engine, obj, guards, step) for obj, step in zip(obligations, row[1:])):
            raise ValueError("INDUCTION_STEP")


def verify_induction(package, query, result):
    from molir import dg, parse

    question, answer = parse(query, INDUCTION_QUERY), parse(result, INDUCTION_RESULT)
    if not isinstance(question, list) or len(question) != 2 or not isinstance(answer, list) or len(answer) != 4:
        raise ValueError("INDUCTION_FORMAT")
    model_id, record = question
    result_model, query_id, verdict, proof = answer
    if model_id != dg(package) or result_model != model_id or query_id != dg(query):
        raise ValueError("INDUCTION_BINDING")
    engine = Engine(parse(package, 0)[0])
    if verdict == 2 and proof == []:
        _validate(engine, record)
        return "UNKNOWN"
    if verdict != 0:
        raise ValueError("INDUCTION_VERDICT")
    check_induction(engine, record, proof)
    return "YES"


def prove_theorem(package, engine, record, *, max_checks=None):
    from molir import dg, pack

    limited = max_checks is not None and 1 + len(engine.rules) > max_checks
    rows = [] if limited else list(_rows(engine, record))
    proven = not limited and all(None not in row for row in rows)
    query = pack(INDUCTION_QUERY, [dg(package), record])
    result = pack(INDUCTION_RESULT, [dg(package), dg(query), 0 if proven else 2, rows if proven else []])
    verdict = verify_induction(package, query, result)
    checks = [{"ruleId": row[0], "status": "PASS" if None not in row else "UNKNOWN",
               "guardIndices": sorted({step[0] for step in row[1:] if step})} for row in rows]
    return {"status": "PASS" if proven else "UNKNOWN", "verdict": verdict,
            "scope": "all-initial-count-vectors-and-bounds", "comparison": COMPARISONS[record[1]],
            "expression": record[2], "ruleChecks": checks,
            **({"stop": "check limit"} if limited else {}),
            "queryCbor": query.hex(), "resultCbor": result.hex()}
