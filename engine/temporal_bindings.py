"""Typed selectors for events sharing a query binding."""

from dataclasses import dataclass
from itertools import groupby
from member_count import OP as COUNT_MEMBERS, map_member_terms

FILTERED_COUNT = 13
LATEST = 14
EVENT_VERSION = 12
HISTORY_OPS = (10, 11, FILTERED_COUNT, LATEST)


def ground_selector(selector, binding):
    records = []
    for record in selector:
        if record[0] != 4:
            records.append(record)
            continue
        _, rule, terms, fixed = record
        if all(binding[index] == entity for index, entity in fixed):
            args = [binding[value] if kind else value for kind, value in terms]
            records.append([3, rule, args])
    return [record for record, _ in groupby(sorted(records))]


def ground_target(target, binding):
    """Substitute one target binding, including state and history conditions."""
    guards = []
    def ground(terms):
        return [[0, binding[i] if var else i] for var, i in terms]

    for guard in target[1]:
        op = guard[0]
        if op == 10:
            guards.append([10, ground_selector(guard[1], binding), *guard[2:]])
        elif op == 11:
            guards.append([11, [ground_selector(selector, binding) for selector in guard[1]]])
        elif op == FILTERED_COUNT:
            preconditions = ground_target([target[0], guard[2]], binding)[1]
            guards.append([op, ground_selector(guard[1], binding), preconditions, *guard[3:]])
        elif op == LATEST:
            guards.append([op, [ground_selector(selector, binding) for selector in guard[1]], guard[2]])
        elif op == COUNT_MEMBERS:
            guards.append(map_member_terms(guard, lambda term: [0, binding[term[1]]] if term[0] else term))
        elif op in (2, 3, 8):
            guards.append([*guard[:-1], ground(guard[-1])])
        elif op in (4, 5, 6, 9):
            guards.append([op, *ground(guard[1:])])
        else:
            guards.append(guard)
    return [[], [g for g, _ in groupby(sorted(guards))]]


def uses_binding(target):
    for guard in target[1]:
        if guard[0] not in HISTORY_OPS or len(guard) < 2 or not isinstance(guard[1], list):
            continue
        selectors = guard[1] if guard[0] in (11, LATEST) else [guard[1]]
        if any(isinstance(record, list) and record and record[0] == 4
               for selector in selectors if isinstance(selector, list) for record in selector):
            return True
    return False


@dataclass(frozen=True)
class BindingSelector:
    parameters: tuple
    alternatives: tuple

    @classmethod
    def read(cls, engine, binders, records):
        if not isinstance(records, list):
            raise ValueError("TEMPORAL_SELECTOR")
        alternatives = []
        parameters = None
        for record in records:
            if (not isinstance(record, list) or len(record) < 2 or type(record[1]) is not int
                    or record[1] not in engine.rules):
                raise ValueError("TEMPORAL_SELECTOR_RULE")
            op, rule, *rest = record
            sorts = engine.rules[rule][0]
            constants, variables, fixed = [], [], []
            if op == 0 and not rest:
                pass
            elif (op == 3 and len(rest) == 1 and isinstance(rest[0], list)
                  and all(type(e) is int for e in rest[0]) and engine.binding_in_domain(sorts, rest[0])):
                constants = list(enumerate(rest[0]))
            elif op == 4 and len(rest) == 2:
                terms, restrictions = rest
                if not isinstance(terms, list) or len(terms) != len(sorts) or not isinstance(restrictions, list):
                    raise ValueError("TEMPORAL_SELECTOR_BINDING")
                for pos, term in enumerate(terms):
                    if not isinstance(term, list) or len(term) != 2 or any(type(t) is not int for t in term):
                        raise ValueError("TEMPORAL_SELECTOR_TERM")
                    kind, value = term
                    if kind == 0 and value in engine.sort[sorts[pos]]:
                        constants.append((pos, value))
                    elif kind == 1 and 0 <= value < len(binders) and binders[value] == sorts[pos]:
                        variables.append((value, pos))
                    else:
                        raise ValueError("TEMPORAL_SELECTOR_TYPE")
                for pair in restrictions:
                    if (not isinstance(pair, list) or len(pair) != 2 or any(type(t) is not int for t in pair)
                            or not 0 <= pair[0] < len(binders) or pair[1] not in engine.sort[binders[pair[0]]]):
                        raise ValueError("TEMPORAL_SELECTOR_FIXED")
                    fixed.append(tuple(pair))
                if fixed != sorted(dict(fixed).items()) or not (variables or fixed):
                    raise ValueError("TEMPORAL_SELECTOR_FIXED")
            else:
                raise ValueError("TEMPORAL_SELECTOR_BINDING")
            indices = tuple(sorted({v for v, _ in variables + fixed}))
            if parameters is not None and parameters != indices:
                raise ValueError("TEMPORAL_SELECTOR_PARAMETERS")
            parameters = indices
            alternatives.append((rule, tuple(constants), tuple(variables), tuple(fixed)))
        return cls(parameters or (), tuple(sorted(set(alternatives))))

    def assignments(self, rule, args):
        for rid, constants, variables, fixed in self.alternatives:
            if rid != rule or any(args[pos] != entity for pos, entity in constants):
                continue
            values = dict(fixed)
            if all(values.setdefault(var, args[pos]) == args[pos] for var, pos in variables):
                yield tuple(values[i] for i in self.parameters)
