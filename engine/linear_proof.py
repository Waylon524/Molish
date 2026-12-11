"""Small proof checker for combinations of certified, same-unit integer inequalities.

Each row is sum(coefficients * counters) <= bound. Discovery can fail or be
replaced freely. Verification only multiplies, adds, and checks lower bounds.
"""

from collections import defaultdict
from math import gcd

from conservation import preserving_rules, valid_expression
from finite import cbor, closure_checks_per_state

CONSERVE, INDUCT, DERIVE, CLOSED = range(4)
FACT, GOAL = range(2)
NEGATE = (1, 0, 5, 4, 3, 2)
MAX_NODES = 128
MAX_TERMS = 256


def require(condition, message):
    if not condition:
        raise ValueError("DERIVATION_" + message)


def comparison(engine, guard):
    return (isinstance(guard, (list, tuple)) and len(guard) == 4 and guard[0] == 7
            and type(guard[1]) is int and guard[1] in range(6)
            and all(valid_expression(engine, x) for x in guard[2:]) and guard[2][0] == guard[3][0])


def negate(guard):
    return [7, NEGATE[guard[1]], *guard[2:]]


def branches(guards):
    # An equality claimed as an invariant has a disequality as its violation.
    if len(guards) == 1 and guards[0][:2] == [7, 1]:
        return [[[7, op, *guards[0][2:]]] for op in (2, 4)]
    return [guards]


def inequality(guard, side):
    _, op, left, right = guard
    require(op != 1 and (side == 0 or (op == 0 and side == 1)), "DIRECTION")
    if side or op in (4, 5):
        left, right = right, left
    coeff = defaultdict(int)
    for sign, expression in ((1, left), (-1, right)):
        for counter, value in expression[2]:
            coeff[counter] += sign * value
    return {k: v for k, v in coeff.items() if v}, right[1] - left[1] - int(op in (2, 4))


def minimum(engine, coeff):
    return sum(min(0, value) * engine.count[counter][1] for counter, value in coeff.items())


def _combine(engine, facts, goals, terms):
    require(isinstance(terms, list) and 0 < len(terms) <= MAX_TERMS, "TERMS")
    coeff = defaultdict(int)
    bound = 0
    unit = None
    previous = ()
    for term in terms:
        require(isinstance(term, list) and len(term) == 4 and all(type(x) is int for x in term), "TERM")
        tag, index, side, weight = term
        key = (tag, index, side)
        require(key > previous and tag in (FACT, GOAL) and 0 < weight < 2**32, "REFERENCE")
        previous = key
        source = facts if tag == FACT else goals
        require(0 <= index < len(source), "REFERENCE")
        guard = source[index]
        require(comparison(engine, guard), "COMPARISON")
        require(unit is None or guard[2][0] == unit, "UNIT")
        unit = guard[2][0]
        row, rhs = inequality(guard, side)
        for counter, value in row.items():
            coeff[counter] += weight * value
        bound += weight * rhs
    lower = minimum(engine, coeff)
    require(previous[0] == GOAL and lower > bound, "NO_CONTRADICTION")
    return {"minimum": lower, "upperBound": bound, "unit": unit, "terms": terms}


def check_branches(engine, facts, goals, proof):
    cases = branches(goals)
    require(isinstance(proof, list) and len(proof) == len(cases), "BRANCHES")
    return [_combine(engine, facts, case, terms) for case, terms in zip(cases, proof)]


def cost(engine, proof):
    """Budget before enumerating any submitted closure or iterating rule schemas."""
    require(isinstance(proof, list) and len(proof) == 2, "FORMAT")
    nodes, final = proof
    require(isinstance(nodes, list) and 0 < len(nodes) <= MAX_NODES, "NODES")
    checks, states = 0, 1
    def term_count(rows):
        require(isinstance(rows, list) and 1 <= len(rows) <= 2 and
                all(isinstance(t, list) and 0 < len(t) <= MAX_TERMS for t in rows), "TERMS")
        return sum(map(len, rows))
    for node in nodes:
        require(isinstance(node, list) and 2 <= len(node) <= 3 and node[0] in range(4), "NODE")
        require(len(node) == (2 if node[0] == CONSERVE else 3), "NODE")
        if node[0] == DERIVE:
            checks += term_count(node[2])
        elif node[0] == CLOSED:
            require(isinstance(node[2], list) and node[2], "CLOSURE")
            states += len(node[2]) - 1
            checks += len(node[2]) * closure_checks_per_state(engine, [[], []])
        else:
            checks += 1 + len(engine.rules)
    return states, checks + term_count(final)


def references(rows):
    return {index for branch in rows for tag, index, _, _ in branch if tag == FACT}


def check_derivation(engine, start, guards, proof, limits):
    states, checks = cost(engine, proof)
    require(states <= limits[1] and checks <= limits[2]
            and len(cbor([start, 9, proof])) <= limits[3], "BUDGET")
    require(start in engine.start, "INITIAL")
    nodes, final = proof
    facts, steps, used = [], [], set()
    for node in nodes:
        kind, guard = node[:2]
        step = {"kind": ("conservation", "induction", "linear", "closure")[kind]}
        if kind == INDUCT:
            from induction import check_induction, specialize
            check_induction(engine, guard, node[2])
            guard = specialize(engine, start, guard)
        require(comparison(engine, guard) and guard[1] != 1, "FACT")
        if kind == CONSERVE:
            require(guard[1] == 0 and engine.guards(start, [guard], ()) and
                    preserving_rules(engine, *guard[2:]) is not None, "CONSERVATION")
        elif kind == CLOSED:
            from molir import check_closure_states
            check_closure_states(engine, start, node[2], [[], [negate(guard)]], [])
        elif kind == DERIVE:
            step["branches"] = check_branches(engine, facts, [negate(guard)], node[2])
            used.update(references(node[2]))
        facts.append(guard)
        steps.append({**step, "conclusion": guard})
    closing = check_branches(engine, facts, guards, final)
    used.update(references(final))
    require(used == set(range(len(facts))), "UNUSED")
    return steps + [{"kind": "contradiction", "branches": closing}]


# Discovery below is untrusted. A bounded Fourier–Motzkin pass carries a
# sparse vector of positive multipliers for each generated inequality.
def _add(a, b, p, q):
    result = {k: p * v for k, v in a.items()}
    for key, value in b.items():
        result[key] = result.get(key, 0) + q * value
    return {k: v for k, v in result.items() if v}


def _find(engine, facts, goals, attempts):
    rows = defaultdict(list)
    # Prefer the most recently derived fact when two bounds are equivalent.
    for tag, sources in ((GOAL, enumerate(goals)), (FACT, reversed(list(enumerate(facts))))):
        for index, guard in sources:
            if not comparison(engine, guard) or guard[1] == 1:
                continue
            for side in range(2 if guard[1] == 0 else 1):
                coeff, bound = inequality(guard, side)
                rows[guard[2][0]].append((coeff, bound, {(tag, index, side): 1}))
    for group in rows.values():
        if len(group) > MAX_TERMS or not any(next(iter(r[2]))[0] == GOAL for r in group):
            continue
        # Keep one-sided variables: their finite domain may be needed at the end.
        active = {k for coeff, _, w in group if next(iter(w))[0] == GOAL for k in coeff}
        todo = sorted({k for coeff, _, _ in group for k in coeff}, key=lambda k: (k not in active, k))
        for key in todo:
            pos, neg, rest = [], [], []
            for row in group:
                value = row[0].get(key, 0)
                (pos if value > 0 else neg if value < 0 else rest).append(row)
            if not pos or not neg:
                continue
            # Retain old bounds as well: eliminating a variable against both
            # directions of the same equality alone would discard useful facts.
            rest = group.copy()
            seen = {(tuple(sorted(x.items())), b) for x, b, _ in rest}
            for x, b, a in pos:
                for y, d, c in neg:
                    attempts[0] -= 1
                    if attempts[0] < 0:
                        return None
                    common = gcd(x[key], -y[key])
                    p, q = -y[key] // common, x[key] // common
                    weights = _add(a, c, p, q)
                    if max(weights.values()) >= 2**32 or len(weights) > MAX_TERMS:
                        continue
                    coeff, bound = _add(x, y, p, q), p * b + q * d
                    if minimum(engine, coeff) > bound and {k[0] for k in weights} == {FACT, GOAL}:
                        return [[*k, v] for k, v in sorted(weights.items())]
                    signature = (tuple(sorted(coeff.items())), bound)
                    if coeff and signature not in seen and len(rest) < MAX_TERMS:
                        seen.add(signature)
                        rest.append((coeff, bound, weights))
            group = rest
    return None


def find_combinations(engine, facts, goals, checks_left):
    attempts = [min(4096, checks_left)]
    result = []
    for case in branches(goals):
        terms = _find(engine, facts, case, attempts)
        if terms is None:
            return None
        result.append(terms)
    return result
