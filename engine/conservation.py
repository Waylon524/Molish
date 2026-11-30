"""Check a proposed linear counter equality against the model's atomic updates."""

from collections import Counter


def valid_expression(engine, expression):
    if not isinstance(expression, (list, tuple)) or len(expression) != 3:
        return False
    unit, constant, terms = expression
    return (isinstance(unit, str) and type(constant) is int and 0 <= constant < 2**32
            and isinstance(terms, (list, tuple))
            and all(isinstance(term, (list, tuple)) and len(term) == 2
                    and type(term[0]) is int and term[0] in engine.count and engine.count[term[0]][0] == unit
                    and type(term[1]) is int and 0 < term[1] < 2**32 for term in terms))


def counter_disequality(engine, guard):
    return (isinstance(guard, (list, tuple)) and len(guard) == 4 and tuple(guard[:2]) == (7, 1)
            and all(valid_expression(engine, expr) for expr in guard[2:]) and guard[2][0] == guard[3][0])


def preserving_rules(engine, left, right):
    """Return each rule's weighted updates if all preserve left minus right identically."""
    weights = Counter()
    for sign, expr in ((1, left), (-1, right)):
        for counter, coefficient in expr[2]:
            weights[counter] += sign * coefficient

    rules = {}
    for rule, (_, _, effects) in sorted(engine.rules.items()):
        constant = 0
        coefficients = Counter()
        updates = []
        for effect in effects:
            if effect[0] != 3 or not weights[effect[1]]:
                continue
            _, counter, direction, amount = effect
            if direction not in (0, 1) or not valid_expression(engine, amount):
                return None
            factor = weights[counter] if direction == 0 else -weights[counter]
            # Each right-hand side reads the same pre-state, including mutable counters.
            constant += factor * amount[1]
            for operand, coefficient in amount[2]:
                coefficients[operand] += factor * coefficient
            updates.append((counter, factor, amount))
        if constant or any(coefficients.values()):
            return None
        rules[rule] = updates
    return rules
