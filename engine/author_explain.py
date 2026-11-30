"""Name the conditions and rules in verified witnesses and negative proof chains."""

from collections import defaultdict

from author import CONTACT
from author_counts import COMPARISONS


def call_text(name, arguments):
    return f"{name}({', '.join(arguments)})"


def applicable_references(references, applicable_ids):
    if applicable_ids is None:
        return references
    return [ref for ref in references if ref["id"] in applicable_ids]


class WitnessExplanation:
    def __init__(self, model, engine, labels, markers, claims):
        self.model = model
        self.engine = engine
        self.labels = labels
        self.markers = markers
        self.relations = {rid: name for name, (rid, _) in model.relations.items()} | {CONTACT: "bound"}
        self.slots = {sid: (name, values) for name, (sid, _, values) in model.slots.items()}
        self.counters = {counter.id: name for name, counter in model.counters.items()}
        self.rule_claims = defaultdict(list)
        self.fact_claims = defaultdict(list)
        for claim in claims:
            target = claim["target"]
            reference = {key: claim[key] for key in ("id", "source", "stance")}
            if "wireId" in target:
                self.rule_claims[target["wireId"]].append(reference)
            elif "relation" in target:
                self.fact_claims[target["relation"], tuple(target["arguments"])].append(reference)

    def chain(self, checked, start):
        position, steps = checked
        named = []
        for atom, reasons, entry_banned in steps:
            condition, = self.conditions([atom], (), start, {}, {}, None)
            step = {"condition": condition["test"]}
            if reasons:
                writers = []
                for rid, fixed, blockers in reasons:
                    name, terms = self.model.compiled_rules[rid]
                    args = [self.labels.get(fixed.get(i)) if var else self.labels[i] for var, i in terms]
                    writers.append({"rule": name, "arguments": args, "blockedBy": blockers})
                step["writers"] = writers
            else:
                step["reason"] = "entry forbidden" if entry_banned else "no permitted writer"
            named.append(step)
        return {"conditionIndex": position, "steps": named}

    def linear_text(self, expression):
        _, constant, terms = expression
        parts = [str(constant)] if constant or not terms else []
        for counter, factor in terms:
            name = self.counters[counter]
            parts.append(name if factor == 1 else f"{factor} * {name}")
        return " + ".join(parts)

    def conservation(self, index, guard, rules, start):
        left, right = guard[2:]
        deltas = []
        for rid, updates in rules.items():
            terms = [{"counter": self.counters[c], "factor": factor, "amount": self.linear_text(amount)}
                     for c, factor, amount in updates]
            deltas.append({"rule": self.model.compiled_rules[rid][0], "wireId": rid, "terms": terms, "netDelta": 0})
        return {"conditionIndex": index, "equality": f"{self.linear_text(left)} == {self.linear_text(right)}",
                "initialValue": self.engine.expr(left, start), "unit": left[0], "ruleDeltas": deltas}

    def conservation_violation(self, guard, states, events):
        left, right = guard[2:]
        before = None
        for step, state in enumerate(states):
            values = [self.engine.expr(left, state), self.engine.expr(right, state)]
            if values[0] != values[1]:
                return {"equality": f"{self.linear_text(left)} == {self.linear_text(right)}", "unit": left[0],
                        "step": step, "rule": events[step - 1]["rule"] if step else None,
                        "before": before, "after": values, "difference": values[0] - values[1]}
            before = values
        raise ValueError("verified counterexample contains no violation of the equality")

    def conditions(self, guards, binding, state, fact_steps, key_steps, applicable_ids):
        rows = []
        for op, *args in guards:
            detail = {}
            if op == 0:
                slot, value = args
                name, values = self.slots[slot]
                test, basis = call_text("is", [name, values[value]]), "state"
            elif op in (2, 3):
                relation, terms = args
                values = self.engine.args(terms, binding)
                names = tuple(self.labels[i] for i in values)
                if relation in self.markers:
                    field, value = self.markers[relation]
                    if op == 3:
                        # The compiler tests all non-default markers together.
                        if relation != self.model.fields[field].relations[0]:
                            continue
                        value = self.model.fields[field].values[0]
                    test, basis = call_text("is", [field, *names, value]), "state"
                else:
                    name = self.relations[relation]
                    test = call_text(name, names)
                    basis = "static table" if self.engine.rels[relation][1] == 0 else "current relation"
                    if op == 3:
                        test, basis = "not " + test, "absent from " + basis
                    if self.engine.rels[relation][1]:
                        detail["sinceStep"] = fact_steps.get((relation, values), 0)
                    if claims := applicable_references(self.fact_claims.get((name, names), []), applicable_ids):
                        detail["factClaims"] = claims
            elif op == 8:
                relation, index, terms = args
                sorts, _, keys = self.engine.rels[relation]
                key = tuple(keys[index])
                values = self.engine.args(terms, binding)
                names = [self.labels[i] for i in values]
                if relation == CONTACT:
                    test = call_text("detached" if index == 0 else "vacant", names)
                else:
                    pattern = ["_"] * len(sorts)
                    for position, name in zip(key, names):
                        pattern[position] = name
                    test = "none " + call_text(self.relations[relation], pattern)
                basis = "vacant key"
                detail["sinceStep"] = key_steps.get((relation, key, values), 0)
            elif op == 7:
                comparison, left, right = args
                test = f"{self.linear_text(left)} {COMPARISONS[comparison]} {self.linear_text(right)}"
                basis = "counter comparison"
                detail.update(values=[self.engine.expr(side, state) for side in (left, right)], unit=left[0])
            elif op in (4, 9):
                names = [self.labels[i] for i in self.engine.args(args, binding)]
                test, basis = (call_text("next", names), "track") if op == 4 else (" != ".join(names), "identity")
            else:
                raise ValueError(f"unsupported author condition {op}")
            rows.append({"test": test, "basis": basis, **detail})
        return rows

    def key_changes(self, delta, step, fact_steps, key_steps):
        # Pair removals and insertions of the same key before describing an atomic exchange.
        changes = {}
        for operation, relation, arguments in delta:
            if operation not in (1, 2):
                continue
            fact_steps[relation, tuple(arguments)] = step
            for positions in self.engine.rels[relation][2]:
                values = tuple(arguments[i] for i in positions)
                key = relation, tuple(positions), values
                change = changes.setdefault(key, {"before": None, "after": None})
                change["after" if operation == 1 else "before"] = [self.labels[i] for i in arguments]
        rows = []
        for key, change in sorted(changes.items()):
            relation, positions, values = key
            rows.append({"relation": self.relations[relation], "positions": [i + 1 for i in positions],
                         "values": [self.labels[i] for i in values], **change,
                         "previousChangeStep": key_steps.get(key, 0)})
            key_steps[key] = step
        return rows

    def annotate(self, row, states, events, target, goal_binding, applicable_ids=None):
        fact_steps, key_steps = {}, {}
        for step, ((rid, binding, delta), event) in enumerate(zip(events, row["events"]), 1):
            name, terms = self.model.compiled_rules[rid]
            author_binding = self.engine.args(terms, binding)
            # Before track specialization, guards also contain the immutable next() premises.
            guards = self.model.rules[name][0][3]
            if not self.engine.guards(states[step - 1], guards, author_binding):
                raise ValueError(f"author premises for {name} disagree with replay at step {step}")
            event["explanation"] = {
                "conditions": self.conditions(guards, author_binding, states[step - 1], fact_steps, key_steps, applicable_ids),
                "ruleClaims": applicable_references(self.rule_claims.get(rid, []), applicable_ids),
                "keyChanges": self.key_changes(delta, step, fact_steps, key_steps),
            }
        row["goalConditions"] = self.conditions(target[1], goal_binding, states[-1], fact_steps, key_steps, applicable_ids)


def chain_text(chain):
    steps = chain["steps"]
    parts = []
    for step in steps:
        condition = step["condition"]
        if "reason" in step:
            parts.append(f"{condition} initially false ({step['reason']})")
            continue
        for writer in step["writers"]:
            name = writer["rule"]
            if writer["arguments"]:
                name = call_text(name, (arg or "_" for arg in writer["arguments"]))
            needs = " & ".join(steps[i]["condition"] for i in writer["blockedBy"])
            parts.append(f"{name} requires {needs} to establish {condition}")
    return " → ".join(parts)


def key_conflict_text(conflict):
    key = call_text("key", map(str, conflict["keyPositions"]))
    reason = ("requires the same key to be both occupied and vacant" if conflict["kind"] == "occupied and vacant"
              else "requires two distinct tuples for the same key")
    return f"{' & '.join(conflict['conditions'])} {reason} in {conflict['relation']} {key}"


def conservation_text(proof):
    return (f"{proof['equality']} holds initially ({proof['initialValue']} {proof['unit']})"
            f" and is preserved by all {len(proof['ruleDeltas'])} rules")


def print_explanation(outcome):
    def sources(claims):
        return ", ".join(f"{c['source']} {c['stance']}" for c in claims)

    def at_step(step):
        return f"step {step}" if step else "initial state"

    def print_conditions(conditions):
        for condition in conditions:
            details = [condition["basis"]]
            if "sinceStep" in condition:
                details.append("since " + at_step(condition["sinceStep"]))
            if "values" in condition:
                details.append(f"{condition['values']} {condition['unit']}")
            if condition.get("factClaims"):
                details.append("claims on positive tuple: " + sources(condition["factClaims"]))
            print(f"      {condition['test']} ({', '.join(details)})")

    for case in outcome.get("cases", [outcome]):
        if "conservation" in case:
            proof = case["conservation"]
            if "cases" in outcome:
                print(f"  initial case {case['caseId']}  {conservation_text(proof)}")
            for rule in proof["ruleDeltas"]:
                terms = [f"{t['factor']:+d} * ({t['amount']})" for t in rule["terms"]]
                print(f"    {rule['rule']}: change in left minus right = {' '.join(terms) or '0'} = 0")
        if "cases" in outcome and "keyConflict" in case:
            print(f"  initial case {case['caseId']}  {key_conflict_text(case['keyConflict'])}")
        if "cases" in outcome and "unreachableChain" in case:
            print(f"  initial case {case['caseId']}  {chain_text(case['unreachableChain'])}")
        if "goalConditions" not in case:
            continue
        if "cases" in outcome:
            print(f"  initial case {case['caseId']}")
        if "claimContext" in case:
            print("  evidence context " + ", ".join(f"{key}={value}" for key, value in case["claimContext"].items()))
        for step, event in enumerate(case["events"], 1):
            explanation = event["explanation"]
            references = sources(explanation["ruleClaims"])
            print(f"    {step}. {call_text(event['rule'], event['binding'])}" + (f" [{references}]" if references else ""))
            print_conditions(explanation["conditions"])
            for change in explanation["keyChanges"]:
                key = call_text("key", map(str, change["positions"]))
                before, after = (call_text(change["relation"], change[side]) if change[side] is not None else "vacant"
                                 for side in ("before", "after"))
                print(f"      {key} [{', '.join(change['values'])}]: {before} -> {after} "
                      f"(previous value since {at_step(change['previousChangeStep'])})")
        print("    goal")
        print_conditions(case["goalConditions"])
