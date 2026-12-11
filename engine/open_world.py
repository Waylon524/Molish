"""Finite open-world quantification, with proof-carrying concrete completions.

A world fixes every uncertain tuple once, before any initial state or transition.
Never interpret an unexamined completion as false.
"""

from dataclasses import replace
from itertools import product
from math import prod

from finite import Engine
from molir import decode_cbor, dg, pack, parse

FAMILY, WORLD_QUERY, WORLD_RESULT = 23, 24, 25
MAX_UNKNOWNS = 256
MAX_WORLDS = 4096
ANSWERS = ("YES", "NO", "UNKNOWN", "CONTINGENT")


def _require(ok, message):
    if not ok:
        raise ValueError("open world: " + message)


def _facts(base, ids, denied):
    core = parse(base, 0)[0]
    engine = Engine(core)
    _require(ids and ids == sorted(set(ids)) and all(i in engine.rels and engine.rels[i][1] == 0 for i in ids),
             "expected distinct static relations")
    false = {(rid, tuple(args)) for rid, args in denied}
    _require([[rid, list(args)] for rid, args in sorted(false)] == denied and not false & engine.static and
             all(i in ids and engine.typed(i, args) for i, args in false), "invalid negative facts")
    known = engine.static | false
    unknown = []
    for rid in ids:
        domains = [sorted(engine.sort[t]) for t in engine.rels[rid][0]]
        size = prod(map(len, domains))
        fixed = sum(i == rid for i, _ in known)
        _require(size - fixed + len(unknown) <= MAX_UNKNOWNS,
                 f"more than {MAX_UNKNOWNS} unknown tuples; narrow the domains or declare known facts")
        unknown.extend((rid, args) for args in product(*domains) if (rid, args) not in known)
    return unknown


def family(model, base):
    ids = sorted(model.relations[name][0] for name in model.open_relations)
    denied = [[rid, list(args)] for rid, args in sorted(model.denied_facts)]
    _facts(base, ids, denied)
    return pack(FAMILY, [base, ids, denied])


def _complete(base, unknown, mask):
    body = parse(base, 0)
    facts = body[0][6]
    facts.extend([rid, list(args)] for i, (rid, args) in enumerate(unknown) if mask & (1 << i))
    facts.sort()
    return pack(0, body)


def _summary(values, total):
    seen = set(values)
    complete = len(values) == total and "UNKNOWN" not in seen
    some = "YES" if "YES" in seen else "NO" if complete else "UNKNOWN"
    every = "NO" if "NO" in seen else "YES" if complete else "UNKNOWN"
    verdict = ("CONTINGENT" if {"YES", "NO"} <= seen else
               every if every == "YES" else some if some == "NO" else "UNKNOWN")
    return dict(verdict=verdict, someWorlds=some, allWorlds=every, complete=complete)


def _sensitivity(values, names):
    # Compare matched pairs differing in exactly one input. Counts are not probabilities.
    impacts = []
    for bit, name in enumerate(names):
        pairs = flips = 0
        example = None
        for mask, left in enumerate(values):
            right = mask | (1 << bit)
            if mask == right or right >= len(values) or "UNKNOWN" in (left, values[right]):
                continue
            pairs += 1
            if left != values[right]:
                flips += 1
                if example is None:
                    example = [mask, right]
        impacts.append(dict(fact=name, comparedPairs=pairs, changedPairs=flips, example=example))
    return sorted(impacts, key=lambda row: (-row["changedPairs"], row["fact"]))


def verify_worlds(package, query, result):
    from author_verify import verify_certificate
    base, ids, denied = parse(package, FAMILY)
    unknown = _facts(base, ids, denied)
    total = 1 << len(unknown)
    model_id, limit, kind, fields = parse(query, WORLD_QUERY)
    _require(model_id == dg(package) and kind in (1, 10, 19) and type(limit) is int and 1 <= limit <= MAX_WORLDS,
             "invalid query or family binding")
    mid, qid, answer, proofs = parse(result, WORLD_RESULT)
    _require((mid, qid) == (model_id, dg(query)) and isinstance(proofs, list)
             and len(proofs) == min(total, limit), "wrong result binding or incomplete world coverage")
    values = []
    for mask, proof in enumerate(proofs):
        concrete = _complete(base, unknown, mask)
        q = pack(kind, [dg(concrete), *fields])
        values.append(verify_certificate(concrete, q, proof)[1])
    verdict = _summary(values, total)["verdict"]
    _require(answer == ANSWERS.index(verdict), "inconsistent world verdict")
    return verdict


def _aggregate(package, limit, rows, total, names):
    values = [row["verdict"] for row in rows]
    summary = _summary(values, total)
    inner = decode_cbor(bytes.fromhex(rows[0]["queryCbor"]))
    kind, fields = inner[3], inner[4][1:]
    _require(kind in (1, 10, 19), "unsupported aggregate query")
    question = pack(WORLD_QUERY, [dg(package), limit, kind, fields])
    proofs = [bytes.fromhex(row["resultCbor"]) for row in rows]
    result = pack(WORLD_RESULT, [dg(package), dg(question), ANSWERS.index(summary["verdict"]), proofs])
    verify_worlds(package, question, result)
    return {**summary, "sensitivity": _sensitivity(values, names),
            "worldVerdicts": values, "queryCbor": question.hex(), "resultCbor": result.hex()}


def check_worlds(model, package, options, limit, check):
    from molish import check_exit_code
    base, ids, denied = parse(package, FAMILY)
    unknown = _facts(base, ids, denied)
    total = 1 << len(unknown)
    labels = {i: name for name, (i, _) in model.entities.items()}
    relations = {i: name for name, (i, _) in model.relations.items()}

    def label(atom):
        rid, args = atom
        return relations[rid] + "(" + ", ".join(labels[i] for i in args) + ")"

    names = list(map(label, unknown))
    worlds = []
    _require(options.get("readouts") is None, "apply quantitative inputs before declaring uncertain relations")
    for mask in range(min(total, limit)):
        concrete = _complete(base, unknown, mask)
        engine = Engine(parse(concrete, 0)[0])
        closed = replace(model, static_facts=engine.static, open_relations=set(), unknown_facts=set(), denied_facts=set())
        item = check(closed, concrete, engine, **options)
        code = check_exit_code(item, all_initials=options.get("all_initials", False),
                               compare_when=options.get("compare_when"))
        worlds.append({"index": mask, "assignment": {name: bool(mask & (1 << i)) for i, name in enumerate(names)},
                       "exitCode": code, "report": item})
    first = worlds[0]["report"]
    queries = {name: _aggregate(package, limit, [w["report"]["queries"][name] for w in worlds], total, names)
               for name in first["queries"]}
    result = {"model": model.name, "modelCbor": package.hex(), "modelDigest": dg(package).hex(),
              "openWorld": {"unknownFacts": names, "deniedFacts": list(map(label, sorted(model.denied_facts))),
                            "total": total, "evaluated": len(worlds), "complete": len(worlds) == total,
                            "limit": limit, "worlds": worlds},
              "queries": queries, "invariants": {}, "expectations": {}}
    for group in ("invariants", "expectations", "theorems", "numericProperties", "refinements"):
        for name in first.get(group, {}):
            values = [w["report"][group][name]["status"] for w in worlds]
            status = "FAIL" if "FAIL" in values else "PASS" if len(worlds) == total and set(values) == {"PASS"} else "UNKNOWN"
            result.setdefault(group, {})[name] = dict(status=status, worldStatuses=values)
    for group in ("properties", "inevitable"):
        for name in first.get(group, {}):
            values = [w["report"][group][name]["verdict"] for w in worlds]
            if group == "properties":
                row = _aggregate(package, limit, [w["report"][group][name] for w in worlds], total, names)
            else:
                row = {**_summary(values, total), "worldVerdicts": values, "sensitivity": _sensitivity(values, names)}
            result.setdefault(group, {})[name] = row
    if "initialCases" in first:
        result["initialCases"] = first["initialCases"]
    return result


def world_lines(report):
    scope = report["openWorld"]
    yield f"open world: {scope['evaluated']}/{scope['total']} completions, {len(scope['unknownFacts'])} unknown facts"
    for group in ("queries", "properties", "inevitable"):
        for name, row in report.get(group, {}).items():
            yield f"{name}: {row['verdict']} (some: {row['someWorlds']}, all: {row['allWorlds']})"
            for impact in row["sensitivity"]:
                if impact["changedPairs"]:
                    yield f"  {impact['fact']}: changes {impact['changedPairs']}/{impact['comparedPairs']} matched pairs"
    for group in ("invariants", "expectations", "theorems", "numericProperties", "refinements"):
        for name, row in report.get(group, {}).items():
            yield f"{name}: {row['status']} (all worlds)"
