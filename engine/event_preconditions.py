"""Type-check the biological predicates sampled before a selected transition."""

from conservation import valid_expression
from member_count import LOCAL, OP as COUNT_MEMBERS, validate_member_count


def validate_preconditions(engine, binders, conditions, event_parameters):
    if not isinstance(conditions, list) or not conditions:
        raise ValueError("TEMPORAL_PRECONDITIONS")

    def check_term(term, sort=None):
        if not isinstance(term, list) or len(term) != 2 or any(type(n) is not int for n in term):
            raise ValueError("TEMPORAL_PRECONDITION_TERM")
        kind, value = term
        if kind == 0 and value in (engine.entities if sort is None else engine.sort[sort]):
            return
        if (kind == 1 and 0 <= value < len(binders)
                and (sort is None or binders[value] == sort or engine.sort[binders[value]] <= engine.sort[sort])
                and (event_parameters is None or value in event_parameters)):
            return
        raise ValueError("TEMPORAL_PRECONDITION_BINDING")

    for g in conditions:
        if not isinstance(g, list) or not g or type(g[0]) is not int:
            raise ValueError("TEMPORAL_PRECONDITION")
        op = g[0]
        if op in (0, 1) and len(g) == 3 and all(type(n) is int for n in g[1:]):
            engine.check_core_guards([g])
        elif (op in (2, 3, 8) and len(g) == (4 if op == 8 else 3)
              and type(g[1]) is int and g[1] in engine.rels and isinstance(g[-1], list)):
            sorts, _, keys = engine.rels[g[1]]
            if op == 8:
                if type(g[2]) is not int or not 0 <= g[2] < len(keys):
                    raise ValueError("TEMPORAL_PRECONDITION_KEY")
                sorts = [sorts[p] for p in keys[g[2]]]
            if len(g[-1]) != len(sorts):
                raise ValueError("TEMPORAL_PRECONDITION_ARITY")
            for term, sort in zip(g[-1], sorts):
                check_term(term, sort)
        elif op in (4, 5, 6, 9) and len(g) == (4 if op == 4 else 3):
            for term in g[1:]:
                check_term(term)
        elif (op == 7 and len(g) == 4 and type(g[1]) is int and 0 <= g[1] < 6
              and valid_expression(engine, g[2]) and valid_expression(engine, g[3]) and g[2][0] == g[3][0]):
            continue
        elif op == COUNT_MEMBERS:
            validate_member_count(engine, binders, g)
            for _, _, terms in g[2]:
                for term in terms:
                    if term != LOCAL:
                        check_term(term)
        else:
            raise ValueError("TEMPORAL_PRECONDITION")
