"""Replay a sufficient ordered subsequence of an already certified witness."""

from dataclasses import dataclass

from finite03 import Engine, cbor
from molish04 import TEMPORAL_QUERY_PREFIX, decode_cbor, dg, parse, replay_witness, verify_query


@dataclass
class SourceWitness:
    engine: object
    initial: tuple
    events: list
    binding: list
    target: list
    forbidden: list


def witness_reader(package, query, result):
    _, _, target, forbidden, _ = verify_query(package, query)
    if query.startswith(TEMPORAL_QUERY_PREFIX):
        from author_temporal import verify_temporal
        engine, cases = verify_temporal(package, query, result)

        def read(case_id):
            if case_id not in cases or cases[case_id][0] != 0:
                raise ValueError("story requires a verified positive witness")
            return cases[case_id][1]
    else:
        engine = Engine(parse(parse(package, 0)[0], 0, 3))

        def read(case_id):
            return replay_witness(package, query, result, case_id)

    def witness(case_id):
        states, events, _, binding = read(case_id)
        return SourceWitness(engine, states[0], events, binding, target, forbidden)

    return witness


def retained_step(engine, state, event, forbidden):
    rule, args, delta = event
    step = engine.step(state, rule, args, forbidden)
    if step is not None and step[1] == delta:
        return step[0]
    return None


def replay_story(witness, selected, retained):
    """Zero selects the entire original query. Positive indices select one original event."""
    count = len(witness.events)
    if type(selected) is not int or not 0 <= selected <= count:
        raise ValueError("invalid selected story step")
    if (not isinstance(retained, list) or any(type(i) is not int or not 1 <= i <= count for i in retained)
            or retained != sorted(set(retained)) or (selected and (not retained or retained[-1] != selected))):
        raise ValueError("invalid retained story steps")
    state = witness.initial
    for i in retained:
        state = retained_step(witness.engine, state, witness.events[i-1], witness.forbidden)
        if state is None:
            raise ValueError("story cannot replay the original bound event and effect")
    goal = witness.engine.guards(state, witness.target[1], witness.binding)
    if not selected and not goal:
        raise ValueError("story does not satisfy the original query and binding")
    return goal


def verify_story(package, query, result, certificate):
    """Independently verify sufficiency using only the model and original proof envelopes."""
    record = decode_cbor(certificate)
    if (not isinstance(record, list) or len(record) != 7 or record[0] != "story-1"
            or record[1:4] != [dg(package), dg(query), dg(result)] or not isinstance(record[4], bytes)):
        raise ValueError("invalid source binding in story certificate")
    _, _, _, _, case_id, selected, retained = record
    witness = witness_reader(package, query, result)(case_id)
    goal = replay_story(witness, selected, retained)
    return {"caseId": case_id.hex(), "scope": "event" if selected else "query",
            "selectedStep": selected or None, "retainedSteps": retained, "originalGoalSatisfied": goal}


def shortest_subsequence(witness, selected, budget):
    """At each original position, retain the shortest prefix reaching each distinct state.

    A selected event pins the last transition and uses biological states. A query
    lookup also tracks its certified history monitor and the original target binding.
    """
    end = selected or len(witness.events)
    original = list(range(1, end + 1))
    engine, start = witness.engine, witness.initial
    if selected and hasattr(engine, "biological"):
        start, engine = engine.biological(start), engine.base
    paths = {start: ()}
    checks = 0
    for i in range(1, end if selected else end + 1):
        extended = paths.copy()  # Keeping the same state skips this event.
        for state, prefix in paths.items():
            if checks == budget:
                return original, checks, False
            checks += 1
            after = retained_step(engine, state, witness.events[i-1], witness.forbidden)
            if after is not None:
                candidate = prefix + (i,)
                prior = extended.get(after)
                # Prefer recent original events when equally short prefixes reach the same state.
                if prior is None or len(candidate) < len(prior) or (len(candidate) == len(prior) and candidate > prior):
                    extended[after] = candidate
        paths = extended
    for state, steps in sorted(paths.items(), key=lambda item: (len(item[1]), tuple(-n for n in item[1]))):
        if checks == budget:
            return original, checks, False
        checks += 1
        if selected:
            if retained_step(engine, state, witness.events[selected-1], witness.forbidden) is not None:
                return [*steps, selected], checks, True
        elif engine.guards(state, witness.target[1], witness.binding):
            return list(steps), checks, True
    raise ValueError("verified source witness failed to replay")


def event_story(model, package, report, request, *, budget):
    if isinstance(request, str) or len(request) != 2:
        raise ValueError("--story expects QUERY STEP (or QUERY goal)")
    name, selection = request
    if name not in model.queries:
        raise ValueError(f"unknown story query {name}")
    if selection == "goal":
        selected = 0
    elif str(selection).isascii() and str(selection).isdigit() and 0 < int(selection) < 2**32:
        selected = int(selection)
    else:
        raise ValueError("story selection must be a positive one-based step or goal")
    if type(budget) is not int or not 1 <= budget < 2**32:
        raise ValueError("analysis-budget must be a positive 32-bit integer")
    output = report["queries"][name]
    query, result = (bytes.fromhex(output[key]) for key in ("queryCbor", "resultCbor"))
    read_witness = witness_reader(package, query, result)
    case_ids = ([row["caseId"] for row in report["initialCases"]] if "initialCases" in report else [report["caseId"]])
    rows = {c["caseId"]: c for c in output["cases"]} if "cases" in output else {case_ids[0]: output}
    analysis = {"query": name, "modelDigest": dg(package).hex(), "scope": "event" if selected else "query",
                "selectedStep": selected or None, "budget": budget, "checks": 0, "cases": [], "complete": True}
    for cid in case_ids:
        outcome = rows.get(cid, {})
        verdict = outcome.get("verdict", "UNKNOWN")
        case = {"caseId": cid, "sourceVerdict": verdict}
        analysis["cases"].append(case)
        if verdict != "YES":
            case["status"] = "no-positive-witness" if verdict == "NO" else "unresolved-query"
            analysis["complete"] &= verdict == "NO"
            continue
        case_id = bytes.fromhex(cid)
        witness = read_witness(case_id)
        if selected > len(witness.events):
            case.update(status="no-such-step-on-witness", sourceLength=len(witness.events))
            continue
        kept, cost, complete = shortest_subsequence(witness, selected, budget - analysis["checks"])
        certificate = cbor(["story-1", dg(package), dg(query), dg(result), case_id, selected, kept])
        goal = replay_story(witness, selected, kept)
        case.update(status="verified", complete=complete, stop="complete" if complete else "analysis budget",
                    retainedSteps=kept, originalGoalSatisfied=goal, sourceLength=len(witness.events),
                    storyCbor=certificate.hex())
        analysis["checks"] += cost
        analysis["complete"] &= complete
    return analysis


def story_lines(report):
    target = report["selectedStep"] or "goal"
    yield f"story {report['query']} {target} ({report['scope']}, {report['checks']}/{report['budget']} checks)"
    for case in report["cases"]:
        steps = ", ".join(map(str, case.get("retainedSteps", [])))
        yield f"  {case['caseId'][:12]} {case['status']}" + (f" original steps [{steps}] ({case['stop']})"
                                                             if "retainedSteps" in case else "")
