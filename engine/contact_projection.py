"""Construct and certify the contact view of one successful author-language query."""

from itertools import product

from author import ALL_ACTORS, ALL_SITES, CONTACT, contact_condition
from author_symbols import read_symbols, symbol_source
from finite03 import cbor
from molish04 import assemble, dg, get_case, make_result, model04, pack, parse, project, verify_query


def project_contacts(package, query, result, case_id, fine_events, render, conditions, target_binding=None):
    raw, roots, expanded, sources, claims = parse(package, 0)
    core = parse(raw, 0, 3)
    # Entity identity survives the projection along with occupancy and track topology.
    def retained(guard):
        return guard[0] == 9 or contact_condition(guard)

    core[0][1] = []
    core[0][2] = []
    core[2] = [rel for rel in core[2] if rel[0] == CONTACT]
    core[3] = []
    core[6] = []
    core[7][1] = [state for state in core[7][1] if dg(cbor(state)) == case_id]
    for start in core[7][1]:
        start[0] = []
        start[2] = []
        start[1] = [fact for fact in start[1] if fact[0] == CONTACT]
    visible = set()
    for record in core[8]:
        record[5] = []
        record[3] = [g for g in record[3] if retained(g)]
        record[4] = [e for e in record[4] if e[0] in (1, 2) and e[1] == CONTACT]
        if record[4]:
            visible.add(record[1])
    core[8] = [record for record in core[8] if record[1] in visible]
    core[0][3] = [row for row in core[0][3] if row[0] == 1]
    claims = [claim for claim in claims if claim[1] == 1 and claim[3][0] == 1 and claim[3][1] in visible]
    _, symbols = read_symbols(package)
    symbols["slots"] = []
    symbols["fields"] = []
    symbols.pop("relations", None)
    symbols.pop("counters", None)
    symbols["version"] = 1
    symbols["rules"] = [[name, params, [v for v in variants if v[0] in visible]]
                        for name, params, variants in symbols["rules"] if any(v[0] in visible for v in variants)]
    sources = [symbol_source(sources[0][3], symbols)]
    coarse = model04(core, roots, expanded, sources, claims)
    assemble(coarse, {})
    _, quantifier, (binders, guards), forbidden, limits = verify_query(package, query)
    target = [binders, [g for g in guards if retained(g)]]
    # The contact model retains rules and their bindings, but has no state slots or compartments.
    coarse_forbid = [entry for entry in forbidden if entry[0] in (0, 3) and entry[1] in visible]
    inner = pack(1, [dg(parse(coarse, 0)[0]), quantifier, target, coarse_forbid, limits], 3)
    cq = pack(1, [dg(coarse), inner])

    sorts = dict(core[1])
    facts = [[CONTACT, list(pair)] for pair in product(sorts[ALL_ACTORS], sorts[ALL_SITES])]
    mappings = {}
    visible_indices = []
    for index, (rule, args, _) in enumerate(fine_events):
        if rule in visible:
            visible_indices.append(index)
        mappings[rule, tuple(args)] = [1, rule, args] if rule in visible else [0]
    cert = pack(6, [[dg(package), dg(query), dg(result), case_id], [dg(coarse), dg(cq)],
                    [[], [], [[fact, fact] for fact in facts]],
                    [[rule, args, action] for (rule, args), action in sorted(mappings.items())]])
    _, events, binding = project(package, query, result, coarse, cq, cert, target_binding=target_binding)
    initial, = core[7][1]
    coarse_result = make_result(coarse, cq, initial, events, binding)
    coarse_case = dg(cbor(initial))
    states, events, _ = get_case(coarse, cq, coarse_result, coarse_case)
    goal = {"retained": [], "omitted": []}
    for guard, source in conditions:
        group = goal["retained" if guard in target[1] else "omitted"]
        if source not in group:
            group.append(source)
    return {"kind": "contacts", "verdict": "YES", "goal": goal, **render(states, events, False),
            "fineEventIndices": visible_indices, "modelCbor": coarse.hex(), "queryCbor": cq.hex(),
            "caseId": coarse_case.hex(), "resultCbor": coarse_result.hex(), "certificateCbor": cert.hex()}
