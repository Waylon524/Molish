"""Name the conditions and rules in verified witnesses and negative proof chains."""

from collections import defaultdict

from author import ALL_ACTORS, ALL_SITES, CONTACT
from author_closure import print_closure_conditions
from author_counts import COMPARISONS
from finite import cbor
from member_count import OP as COUNT_MEMBERS, member_total
from temporal_bindings import HISTORY_OPS, ground_selector


def call_text(name, arguments):
    return f"{name}({', '.join(arguments)})"


def applicable_references(references, applicable_ids):
    if applicable_ids is None:
        return references
    return [ref for ref in references if ref["id"] in applicable_ids]


def history_explanation(conditions, events, states, engine, binding=()):
    """Name the replayed events establishing each query-local history condition."""
    rows = []
    for guard, text in conditions:
        op = guard[0]
        if op not in HISTORY_OPS:
            continue
        selectors = [ground_selector(s, binding) for s in (guard[1] if op in (11, 14) else [guard[1]])]
        matched = []
        for step, (rule, args, _) in enumerate(events, 1):
            whole, instance = [0, rule], [3, rule, list(args)]
            if op == 14:
                if any(whole in s or instance in s for s in selectors):
                    matched = [step]
                continue
            selector = selectors[len(matched) if op == 11 else 0]
            if whole not in selector and instance not in selector:
                continue
            if op == 13 and not engine.base.guards(engine.biological(states[step - 1]), guard[2], binding):
                continue
            matched.append(step)
            if op == 11 and len(matched) == len(selectors):
                break
        since = next((i + 1 for i in reversed(range(len(states) - 1))
                      if not engine.guards(states[i], [guard], binding)), 0)
        basis = {10: "event count", 11: "event sequence", 13: "event count with precondition", 14: "latest event"}
        row = {"test": text, "basis": basis[op],
               "matchingSteps": matched, "sinceStep": since}
        if op in (10, 13):
            row["count"] = len(matched)
        if op == 13:
            row["preStateSteps"] = [step - 1 for step in matched]
        rows.append(row)
    return rows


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
        return {"conditionIndex": position, "steps": self.chain_steps(steps, start)}

    def capacity_bound(self, checked, guard, condition, start):
        index, predicate, relation, position, upper = checked[:5]
        marker = guard[2][predicate][1]
        if marker in self.markers:
            field, value = self.markers[marker]
            marker_text = call_text("is", [field, "member", value])
        else:
            marker_text = call_text(self.relations[marker], ["member"])
        types = {sort: name for name, (sort, _, _) in self.model.groups.items()}
        types.update({ALL_ACTORS: "actor", ALL_SITES: "site"})
        resource_sort = self.engine.rels[relation][0][1 - position]
        initially_marked = sum(r == marker for r, _ in self.engine.facts(start, marker))
        proof = {"conditionIndex": index, "condition": condition, "predicateIndex": predicate,
                 "marker": marker_text, "memberType": types[guard[1]],
                 "relation": self.relations[relation], "memberPosition": position + 1,
                 "resourceType": types[resource_sort], "keyPosition": 2 - position,
                 "upperBound": upper, "initialMarkedCount": initially_marked,
                 "checkedRuleCount": len(self.engine.rules)}
        if len(checked) > 5:
            allowed, member_pos, members, resources = checked[5:]
            proof["staticCover"] = {"relation": self.relations[allowed], "memberPosition": member_pos + 1,
                                    "members": [self.labels[m] for m in members],
                                    "resources": [self.labels[r] for r in resources]}
        return proof

    def chain_steps(self, steps, start):
        named = []
        for atom, reasons, entry_banned in steps:
            if atom[0] == 3 and atom[1] in self.markers:
                # One missing enum marker excludes just that particular value.
                field, value = self.markers[atom[1]]
                member, = self.engine.args(atom[2], ())
                condition = "not " + call_text("is", [field, self.labels[member], value])
            else:
                detail, = self.conditions([atom], (), start, {}, {}, {}, None)
                condition = detail["test"]
            step = {"condition": condition}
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
        return named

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

    def conditions(self, guards, binding, state, state_steps, fact_steps, key_steps, applicable_ids,
                   *, step=0, counter_since=None):
        rows = []
        for guard in guards:
            op, *args = guard
            detail = {}
            if op == 0:
                slot, value = args
                name, values = self.slots[slot]
                test, basis = call_text("is", [name, values[value]]), "state"
                detail["sinceStep"] = state_steps.get(name, 0)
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
                    detail["sinceStep"] = state_steps.get((field, values[0]), 0)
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
                if counter_since is not None:
                    detail["sinceStep"] = counter_since(guard, step)
            elif op == COUNT_MEMBERS:
                sort, atoms, comparison, threshold = args
                predicate_op, relation, terms = atoms[0]
                names = ["member" if kind == 2 else self.labels[binding[i] if kind else i] for kind, i in terms]
                if relation in self.markers:
                    field, value = self.markers[relation]
                    value = value if predicate_op == 2 else self.model.fields[field].values[0]
                    predicate = call_text("is", [field, *names, value])
                else:
                    predicate = call_text(self.relations[relation], names)
                group = next(name for name, (i, _, _) in self.model.groups.items() if i == sort)
                test = f"count(member: {group} where {predicate}) {COMPARISONS[comparison]} {threshold}"
                basis = "current member count"
                detail["count"] = member_total(self.engine, state, guard, binding)
                if counter_since is not None:
                    detail["sinceStep"] = counter_since(guard, step, binding)
            elif op in (4, 9):
                names = [self.labels[i] for i in self.engine.args(args, binding)]
                test, basis = (call_text("next", names), "track") if op == 4 else (" != ".join(names), "identity")
            else:
                raise ValueError(f"unsupported author condition {op}")
            rows.append({"test": test, "basis": basis, **detail})
        return rows

    def record_changes(self, delta, step, state_steps, fact_steps, key_steps):
        # A same-value assignment leaves its original step in place.
        changes = {}
        for operation, symbol, arguments in delta:
            if operation == 0:
                name, _ = self.slots[symbol]
                state_steps[name] = step
                continue
            if operation not in (1, 2):
                continue
            relation = symbol
            if relation in self.markers:
                # Removing the final marker restores the member's default value.
                field, _ = self.markers[relation]
                state_steps[field, arguments[0]] = step
                continue
            fact_steps[relation, tuple(arguments)] = step
            # Pair removals and insertions of the same key in this atomic event.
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
        state_steps, fact_steps, key_steps = {}, {}, {}
        checked_comparisons = {}

        def counter_since(guard, step, binding=()):
            # At each use this guard is true. Look back only as far as its previous
            # verified use, keeping earlier truth across atomic changes to either side.
            key = cbor(guard), tuple(binding)
            last_check, origin = checked_comparisons.get(key, (-1, 0))
            for earlier in range(step - 1, last_check, -1):
                if not self.engine.guards(states[earlier], [guard], binding):
                    origin = earlier + 1
                    break
            checked_comparisons[key] = (step, origin)
            return origin

        for step, ((rid, binding, delta), event) in enumerate(zip(events, row["events"]), 1):
            name, terms = self.model.compiled_rules[rid]
            author_binding = self.engine.args(terms, binding)
            # Before track specialization, guards also contain the immutable next() premises.
            guards = self.model.rules[name][0][3]
            if not self.engine.guards(states[step - 1], guards, author_binding):
                raise ValueError(f"author premises for {name} disagree with replay at step {step}")
            conditions = self.conditions(guards, author_binding, states[step - 1],
                                         state_steps, fact_steps, key_steps, applicable_ids,
                                         step=step - 1, counter_since=counter_since)
            key_changes = self.record_changes(delta, step, state_steps, fact_steps, key_steps)
            event["explanation"] = {
                "conditions": conditions,
                "ruleClaims": applicable_references(self.rule_claims.get(rid, []), applicable_ids),
                "keyChanges": key_changes,
            }
        row["goalConditions"] = self.conditions(target[1], goal_binding, states[-1],
                                                state_steps, fact_steps, key_steps, applicable_ids,
                                                step=len(events), counter_since=counter_since)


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


def count_bound_text(proof):
    return (f"at most {proof['upperBound']} of {proof['populationSize']} members "
            f"can match the predicate in {proof['condition']}")


def capacity_bound_text(proof):
    if cover := proof.get("staticCover"):
        ends = [label + " " + ", ".join(cover[label]) for label in ("members", "resources") if cover[label]]
        reason = (f"every allowed pair in {cover['relation']} touches the following cover ({' / '.join(ends)})"
                  if ends else f"{cover['relation']} contains no allowed pairs")
        return (f"at most {proof['upperBound']} {proof['memberType']} members can match because "
                f"{proof['relation']} requires distinct {proof['resourceType']} partners and {reason}")
    return (f"at most {proof['upperBound']} {proof['memberType']} members can match because "
            f"{proof['relation']} covers each member satisfying {proof['marker']} and "
            f"key({proof['keyPosition']}) requires distinct {proof['resourceType']} partners")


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
            if "matchingSteps" in condition:
                details.append("matching steps " + str(condition["matchingSteps"]))
            if "preStateSteps" in condition:
                details.append("pre-state frames " + str(condition["preStateSteps"]))
            if "count" in condition:
                details.append(f"count {condition['count']}")
            if condition.get("factClaims"):
                details.append("claims on positive tuple: " + sources(condition["factClaims"]))
            print(f"      {condition['test']} ({', '.join(details)})")

    for case in outcome.get("cases", [outcome]):
        print_closure_conditions(case, "cases" in outcome)
        if "capacityBound" in case:
            proof = case["capacityBound"]
            if "cases" in outcome:
                print(f"  initial case {case['caseId']}  {capacity_bound_text(proof)}")
            print(f"    {proof['initialMarkedCount']} initially marked members covered by "
                  f"{proof['relation']} at position {proof['memberPosition']}. "
                  f"All {proof['checkedRuleCount']} rule updates preserve coverage.")
        if "countBound" in case:
            proof = case["countBound"]
            if "cases" in outcome:
                print(f"  initial case {case['caseId']}  {count_bound_text(proof)}")
            for member in proof["excludedMembers"]:
                print(f"    {member['member']}: {chain_text(member)}")
        if "localProof" in case:
            if "cases" in outcome:
                print(f"  initial case {case['caseId']}")
            for part in case["localProof"]["slices"]:
                print(f"    {part['subject']}: verified closure of {part['states']} projected states")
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
