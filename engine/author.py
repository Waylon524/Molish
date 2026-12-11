"""Compile named, finite mechanism models to MolIR or an open model family."""

import re
from itertools import groupby
from dataclasses import dataclass, field
from pathlib import Path

from author_syntax import instantiate, read_declarations, violation_targets
from author_symbols import symbol_source
from author_evidence import KINDS, STANCES, lower_evidence, source_record
from author_counts import COMPARISONS, Counter, comparison, event_count_cap, linear, natural
from finite import C, V, Engine, adds, cbor, drops, free, has, skel, template
from local_rules import lower_rules
from member_count import LOCAL, OP as COUNT_MEMBERS
from molir import assemble, dg, model_package

NAME = r"[A-Za-z_][A-Za-z_0-9]*"
LIBRARY = Path(__file__).resolve().parents[1] / "author" / "lib"
CONTACT, ALL_ACTORS, ALL_SITES = 1, 1, 2
BUILTIN_CALLS = {"is", "set", "bound", "detached", "vacant", "next", "occupy", "vacate"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def names(raw):
    values = [item.strip() for item in raw.split(",")]
    require(all(re.fullmatch(NAME, value) for value in values), f"expected comma-separated names in {raw!r}")
    return values


def parameters(raw):
    result = {}
    for item in raw.split(",") if raw else ():
        match = re.fullmatch(rf"\s*({NAME})\s*:\s*({NAME})\s*", item)
        require(match, f"expected name: type in {item!r}")
        name, kind = match.groups()
        require(name not in result, f"duplicate parameter {name}")
        result[name] = kind
    return result


def call(raw):
    match = re.fullmatch(rf"({NAME})\s*\(([^()]*)\)", raw.strip())
    require(match, f"expected a call in {raw!r}")
    return match[1], names(match[2])


def expression(raw):
    raw = raw.strip()
    if re.match(rf"count\s*\(\s*{NAME}\s*:", raw):
        raise ValueError("member counts are query and invariant conditions")
    if match := re.fullmatch(rf"(increase|decrease) ({NAME}) by (.+)", raw):
        return match[1] + " by", [match[2], match[3]]
    if match := re.fullmatch(r"(.+?)\s*(==|!=|<=|>=|<|>)\s*(.+)", raw):
        return match[2], [match[1].strip(), match[3].strip()]
    if match := re.fullmatch(rf"(not|none|add|remove)\s+({NAME}\s*\(.*\))", raw):
        op, args = call(match[2])
        if match[1] == "none":
            args = [None if arg == "_" else arg for arg in args]
        return match[1] + " " + op, args
    return call(raw)


def calls(raw):
    return [expression(item) for item in raw.split("&")]


def unique(records):
    # Canonical MolIR sets can acquire duplicates after constant substitution.
    return [item for item, _ in groupby(sorted(records))]


def split_outer(text, delimiter):
    """Split conjunctions or argument lists while keeping nested calls together."""
    depth = start = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            require(depth >= 0, f"unmatched ')' in {text!r}")
        elif char == delimiter and depth == 0:
            yield text[start:index].strip()
            start = index + 1
    require(depth == 0, f"unmatched '(' in {text!r}")
    yield text[start:].strip()


def event_variables(pattern):
    return {value for kind, value in pattern[2] if kind} if pattern[0] == 3 else set()


def contact_condition(guard):
    return guard[0] == 4 or (guard[0] in (2, 3, 8) and guard[1] == CONTACT)


def reads_occupancy(guard):
    if guard[0] in (12, 13):
        return any(reads_occupancy(part) for part in guard[2])
    return guard[0] in (2, 3, 8) and guard[1] == CONTACT


@dataclass
class StateField:
    group: str
    values: list
    relations: list

    def instructions(self, owner, value, effect):
        # Each non-default enum value has a unary marker. Assignment atomically
        # clears the other markers, including on writes without a preceding is().
        if effect:
            return [(adds if i == value else drops)(rid, owner)
                    for i, rid in enumerate(self.relations, 1)]
        if value:
            return [has(self.relations[value - 1], owner)]
        return [[3, rid, [owner]] for rid in self.relations]


@dataclass
class Initial:
    values: dict = field(default_factory=dict)
    facts: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)


@dataclass
class AuthorModel:
    name: str = ""
    entities: dict = field(default_factory=dict)  # symbol -> (ID, author kind)
    groups: dict = field(default_factory=dict)    # sort -> (ID, kind, members)
    slots: dict = field(default_factory=dict)     # slot -> (ID, owner, ordered enum labels)
    readonly_slots: set = field(default_factory=set)
    fields: dict = field(default_factory=dict)    # state name -> per-member enum
    relations: dict = field(default_factory=dict)  # name -> (relation ID, ordered group names)
    dynamic_keys: dict = field(default_factory=dict)  # mutable relation -> unique keys
    open_relations: set = field(default_factory=set)
    denied_facts: set = field(default_factory=set)
    unknown_facts: set = field(default_factory=set)
    static_facts: set = field(default_factory=set)        # (relation ID, ordered entity IDs)
    next_relation_id: int = CONTACT + 1
    diagnostics: list = field(default_factory=list)
    tracks: dict = field(default_factory=dict)
    initial: Initial = field(default_factory=Initial)
    alternatives: list = field(default_factory=list)
    uses_occupancy: bool = False
    imports_occupancy: bool = False
    templates: dict = field(default_factory=dict)
    predicates: dict = field(default_factory=dict)  # parameter groups and typed primitive guards
    import_digests: dict = field(default_factory=dict)
    mechanisms: dict = field(default_factory=dict)
    refinements: dict = field(default_factory=dict)
    numeric_properties: dict = field(default_factory=dict)
    properties: dict = field(default_factory=dict)
    discoveries: list = field(default_factory=list)
    obligations: list = field(default_factory=list)
    rules: dict = field(default_factory=dict)     # rule -> (MolIR record, source template)
    rule_parameters: dict = field(default_factory=dict)
    queries: dict = field(default_factory=dict)
    invariants: dict = field(default_factory=dict)  # name -> forbidden state target
    theorems: dict = field(default_factory=dict)
    lemma_premises: dict = field(default_factory=dict)
    invariant_parts: dict = field(default_factory=dict)
    inevitable: list = field(default_factory=list)
    directives: list = field(default_factory=list)
    target_parameters: dict = field(default_factory=dict)  # query/invariant -> ordered variable names
    expectations: dict = field(default_factory=dict)  # query -> expected reachability
    scoped_expectations: list = field(default_factory=list)  # (query, expectation, source, ground guards)
    query_conditions: dict = field(default_factory=dict)  # named goal conditions in source order
    compiled_rules: dict = field(default_factory=dict)  # wire ID -> (name, author operands)
    sources: dict = field(default_factory=dict)
    citations: list = field(default_factory=list)
    counters: dict = field(default_factory=dict)
    query_quantifiers: dict = field(default_factory=dict)

    def unused(self, name):
        require(name not in {"actor", "site", "track"} and not any(name in table for table in
                (self.entities, self.groups, self.slots, self.fields, self.relations,
                 self.templates, self.predicates, self.rules, self.queries, self.invariants, self.theorems,
                 self.sources, self.counters, self.numeric_properties, self.properties, self.refinements, self.mechanisms)),
                f"duplicate or reserved name {name}")

    def allocate_relations(self, count):
        first = self.next_relation_id
        self.next_relation_id += count
        return list(range(first, self.next_relation_id))

    def entity(self, name, kind):
        self.unused(name)
        self.entities[name] = (len(self.entities) + 1, kind)

    def terms(self, arguments, kinds, env):
        require(len(arguments) == len(kinds), f"expected {len(kinds)} arguments, got {len(arguments)}")
        result = []
        for arg, kind in zip(arguments, kinds):
            if arg in env:
                actual, term, _ = env[arg]
            else:
                require(arg in self.entities, f"unknown entity or parameter {arg}")
                identity, actual = self.entities[arg]
                term = C(identity)
            require(kind is None or kind == actual, f"{arg} has type {actual}, expected {kind}")
            result.append(term)
        return result

    def group_term(self, arg, group, env):
        _, kind, members = self.groups[group]
        term, = self.terms([arg], [kind], env)
        # Templates are checked again against concrete groups at instantiation.
        matches = env[arg][2] in (None, group) if arg in env else arg in members
        require(matches, f"{arg} must belong to {group}")
        return term

    def field_value(self, args, env):
        require(len(args) == 3 and args[0] in self.fields, "expected is/set(field, owner, value)")
        field = self.fields[args[0]]
        owner, label = args[1:]
        term = self.group_term(owner, field.group, env)
        require(label in field.values, f"unknown value {label} for {args[0]}")
        return field, term, field.values.index(label)

    def instructions(self, op, args, env, effect=False, *, mechanism=False):
        if op in self.predicates:
            require(not effect, f"predicate {op} can only be read")
            guards = instantiate(self, op, args, env)
            if mechanism and any(map(reads_occupancy, guards)):
                self.uses_occupancy = True
            return guards
        if op in ("increase by", "decrease by"):
            name, amount = args
            require(effect and name in self.counters, f"expected a counter update for {name}")
            counter = self.counters[name]
            require(not counter.readonly, f"read-only counter {name}")
            return [[3, counter.id, int(op == "decrease by"), linear(amount, self.counters, counter.unit)]]
        if op in COMPARISONS and (op != "!=" or any(a in self.counters or not re.fullmatch(NAME, a) for a in args)):
            require(not effect, "counter comparison is a condition")
            return [comparison(op, args, self.counters)]
        if op.startswith("not "):
            name = op[4:]
            require(not effect and (name in self.relations or name == "bound"), "not expects a relation condition")
            guard, = self.instructions(name, args, env, mechanism=mechanism)
            return [[3, *guard[1:]]]
        if op.startswith("none "):
            name = op[5:]
            require(not effect and name in self.dynamic_keys, "none expects a keyed dynamic relation condition")
            rid, groups = self.relations[name]
            require(len(args) == len(groups), f"{name} expects {len(groups)} arguments")
            positions = [i for i, arg in enumerate(args) if arg is not None]
            keys = self.dynamic_keys[name]
            require(positions in keys, f"fixed positions in none {name} must match a declared key")
            terms = [self.group_term(args[i], groups[i], env) for i in positions]
            return [free(rid, keys.index(positions), *terms)]
        if op.startswith(("add ", "remove ")):
            action, name = op.split()
            require(effect and name in self.dynamic_keys, f"{action} expects a dynamic relation effect")
            guard, = self.instructions(name, args, env)
            return [[1 if action == "add" else 2, *guard[1:]]]
        if op == "!=":
            require(not effect, "entity inequality is a condition and can only be read")
            return [[9, *self.terms(args, (None, None), env)]]
        if op in self.relations:
            if effect:
                raise ValueError(f"use add/remove for {op}" if op in self.dynamic_keys else f"static relation {op} is read-only")
            rid, groups = self.relations[op]
            arity = "two" if len(groups) == 2 else str(len(groups))
            require(len(args) == len(groups), f"{op} expects {arity} arguments")
            return [has(rid, *(self.group_term(arg, group, env) for arg, group in zip(args, groups)))]
        if op == ("set" if effect else "is"):
            if args[0] in self.fields:
                field, owner, value = self.field_value(args, env)
                return field.instructions(owner, value, effect)
            require(len(args) == 2 and args[0] in self.slots, f"expected a declared state and value in {op}")
            require(not effect or args[0] not in self.readonly_slots, f"read-only state {args[0]}")
            slot, _, values = self.slots[args[0]]
            require(args[1] in values, f"unknown value {args[1]} for {args[0]}")
            return [[0, slot, values.index(args[1])]]
        signatures = {"occupy": ("actor", "site"), "vacate": ("actor", "site")} if effect else {
            "bound": ("actor", "site"), "detached": ("actor",), "vacant": ("site",),
            "next": ("track", "site", "site")}
        require(op in signatures, f"unknown {'effect' if effect else 'condition'} {op}")
        terms = self.terms(args, signatures[op], env)
        if op == "next":
            return [[4, *terms]]
        if mechanism:
            self.uses_occupancy = True
        if op in ("bound", "occupy", "vacate"):
            return [{"bound": has, "occupy": adds, "vacate": drops}[op](CONTACT, *terms)]
        return [free(CONTACT, 0 if op == "detached" else 1, *terms)]

    def parameter_env(self, params, is_template=False):
        env, binders = {}, []
        for index, (arg, sort) in enumerate(params.items()):
            require(arg not in self.entities and arg not in self.slots and arg not in self.fields and arg not in self.counters,
                    f"parameter shadows declaration {arg}")
            if is_template:
                require(sort in ("entity", "actor", "site", "track"), f"unknown template type {sort}")
                kind = sort
            else:
                require(sort in self.groups, f"unknown group {sort}")
                sort_id, kind, _ = self.groups[sort]
                binders.append(sort_id)
            env[arg] = (kind, V(index), None if is_template else sort)
        return env, binders

    def condition_calls(self, raw):
        for item in raw.split("&"):
            text = item.strip()
            if (match := re.fullmatch(rf"({NAME})\s*\(\s*\)", text)) and match[1] in self.predicates:
                yield (match[1], []), text
                continue
            if not text.startswith("all "):
                yield expression(text), text
                continue
            op, args = call(text[4:])
            require(op == "is" and len(args) == 3, "expected all is(field, group, value)")
            name, group, value = args
            require(name in self.fields, f"all is expects a per-member state, got {name}")
            require(group == self.fields[name].group, f"all is({name}, ...) expects group {self.fields[name].group}")
            for member in self.groups[group][2]:
                yield ("is", [name, member, value]), f"is({name}, {member}, {value})"

    def state_conditions(self, source, env):
        if re.match(rf"count\s*\(\s*{NAME}\s*:", source):
            count = re.fullmatch(rf"count\s*\(\s*({NAME})\s*:\s*({NAME})\s+where\s+"
                                 rf"({NAME}\s*\([^()]*\))\s*\)\s*(==|!=|<=|>=|<|>)\s*([0-9]+)", source)
            require(count, "expected count(member: Type where predicate(...)) compared with an unsigned integer")
            member, group, predicate, comparison_op, threshold = count.groups()
            require(member not in env, f"count member shadows query parameter {member}")
            self.parameter_env({member: group})
            sort, kind, _ = self.groups[group]
            inner_env = {**env, member: (kind, LOCAL, group)}
            op, args = call(predicate)
            require(op in self.predicates or op in self.relations or (op == "is" and len(args) == 3 and args[0] in self.fields),
                    "count expects a typed relation or a per-member state predicate")
            atoms = unique(self.instructions(op, args, inner_env))
            require(all(atom[0] in (2, 3) for atom in atoms), "count expects only relation or per-member state tests")
            require(all(LOCAL in atom[2] for atom in atoms), f"count predicate must reference {member}")
            yield [COUNT_MEMBERS, sort, atoms, COMPARISONS.index(comparison_op), natural(threshold)], source
        else:
            for invocation, text in self.condition_calls(source):
                for guard in self.instructions(*invocation, env):
                    yield guard, text

    def initial_conditions(self, text):
        try:
            return unique([g for part in split_outer(text, "&") for g, _ in self.state_conditions(part, {})])
        except ValueError as error:
            raise ValueError(f"when initial expects ground current-state conditions: {error}") from None

    def initial_case_ids(self, engine, text):
        guards = self.initial_conditions(text)
        require(CONTACT in engine.rels or not any(map(reads_occupancy, guards)),
                "undeclared occupancy in initial selector")
        return [dg(cbor(start)).hex() for start in engine.start if engine.guards(start, guards, ())]

    def target(self, name, raw_params, goal):
        params = parameters(raw_params)
        env, binders = self.parameter_env(params)
        conditions = []
        for source in split_outer(goal, "&"):
            if source.startswith("occurs "):
                match = re.fullmatch(r"occurs\s+(.+?)\s*(==|!=|<=|>=|<|>)\s*([0-9]+)", source)
                require(match, "expected occurs rule >= number (or another count comparison)")
                op, threshold = COMPARISONS.index(match[2]), natural(match[3])
                event_count_cap(op, threshold)
                clause = re.fullmatch(r"(.+?)\s+when\s*\((.+)\)", match[1])
                if clause:
                    event = self.event_pattern(clause[1], env)
                    bound = event_variables(event)
                    pre_env = {key: entry for key, entry in env.items() if entry[1][1] in bound}
                    pre = unique([g for part in split_outer(clause[2], "&")
                                  for g, _ in self.state_conditions(part, pre_env)])
                    require(pre, "an event precondition must contain a state condition")
                    guard = [13, event, pre, op, threshold]
                else:
                    guard = [10, self.event_pattern(match[1], env), op, threshold]
                conditions.append((guard, source))
            elif match := re.fullmatch(r"latest\s*\((.+)\)\s*==\s*(.+)", source):
                listed = [self.event_pattern(item, env) for item in split_outer(match[1], ",")]
                events = unique(listed)
                require(len(events) == len(listed), "latest expects distinct event selectors")
                require(all(event_variables(event) == event_variables(events[0]) for event in events),
                        "latest selectors must bind the same query parameters")
                wanted = 0
                if match[2] != "none":
                    selected = self.event_pattern(match[2], env)
                    require(selected in events, "latest expects one of its listed selectors or none")
                    wanted = events.index(selected) + 1
                conditions.append(([14, events, wanted], source))
            elif source.startswith("sequence "):
                events = re.split(r"\s+then\s+", source[len("sequence "):])
                require(len(events) >= 2, "expected sequence rule then rule")
                conditions.append(([11, [self.event_pattern(event, env) for event in events]], source))
            else:
                conditions.extend(self.state_conditions(source, env))
        self.target_parameters[name] = list(params)
        return [binders, unique([g for g, _ in conditions])], conditions

    def event_pattern(self, text, env):
        match = re.fullmatch(rf"({NAME})(?:\s*\(([^()]*)\))?", text.strip())
        require(match and match[1] in self.rules, f"event history expects a declared rule, got {text!r}")
        name, raw = match.groups()
        if raw is None:
            return [0, name]
        args = names(raw) if raw.strip() else []
        sorts = self.rules[name][0][2]
        require(len(args) == len(sorts), f"{name} expects {len(sorts)} event arguments")
        groups = {sort: group for group, (sort, _, _) in self.groups.items()}
        return [3, name, [self.group_term(arg, groups[sort], env) for arg, sort in zip(args, sorts)]]

    def wire_guard(self, guard):
        # Specialization can turn one author event into several concrete MolIR rules.
        if guard[0] in (10, 13):
            return [guard[0], self.rule_selectors(guard[1]), *guard[2:]]
        if guard[0] in (11, 14):
            return [guard[0], [self.rule_selectors(event) for event in guard[1]], *guard[2:]]
        return guard

    def intervention(self, item):
        """Return the display text and a constraint, keeping rule names until specialization."""
        match = re.fullmatch(rf"(?:(entering)\s+)?({NAME})(?:\s*\(([^()]*)\))?", item.strip())
        require(match, f"invalid intervention {item!r}")
        entering, name, raw = match.groups()
        args = names(raw) if raw and raw.strip() else []
        if entering:
            require(name == "is" and len(args) == 2 and args[0] in self.slots,
                    "entering expects is(fixed_state, value) for a state owned by a single entity")
            guard, = self.instructions("is", args, {})
            _, slot, value = guard
            return f"entering is({', '.join(args)})", [1, slot, value]
        require(name in self.rules, f"unknown intervention rule {name}")
        if raw is None:
            return name, [0, name]
        sorts = self.rules[name][0][2]
        require(len(args) == len(sorts), f"{name} expects {len(sorts)} intervention arguments")
        groups = {sort: group for group, (sort, _, _) in self.groups.items()}
        values = [self.group_term(arg, groups[sort], {})[1] for arg, sort in zip(args, sorts)]
        return f"{name}({', '.join(args)})", [3, name, values]

    def forbidden(self, disabled):
        records = []
        for item in disabled:
            _, constraint = self.intervention(item)
            if constraint[0] == 1:
                records.append(constraint)
                continue
            if constraint[0] == 3:
                constraint = [3, constraint[1], [C(value) for value in constraint[2]]]
            records.extend(self.rule_selectors(constraint))
        return unique(records)

    def rule_selectors(self, pattern):
        records = []
        for rid, (origin, mapping) in self.compiled_rules.items():
            if pattern[1] != origin:
                continue
            if pattern[0] == 0:
                records.append([0, rid])
                continue
            wire_terms, fixed = [], {}
            for (dynamic, index), term in zip(mapping, pattern[2]):
                if dynamic:
                    wire_terms.append((index, term))
                elif term[0]:
                    if fixed.setdefault(term[1], index) != index:
                        break
                elif term[1] != index:
                    break
            else:
                operands = [term for _, term in sorted(wire_terms)]
                if fixed or any(kind for kind, _ in operands):
                    records.append([4, rid, operands, [list(row) for row in sorted(fixed.items())]])
                else:
                    records.append([3, rid, [value for _, value in operands]])
        return records

    def rule(self, name, params, body, is_template):
        self.unused(name)
        env, binders = self.parameter_env(params, is_template)

        counts = []

        def read_guards(raw):
            parsed = []
            for part in split_outer(raw, "&"):
                if not is_template and re.match(rf"count\s*\(\s*{NAME}\s*:", part):
                    counts.extend(g for g, _ in self.state_conditions(part, env))
                else:
                    parsed.extend(invocation for invocation, _ in self.condition_calls(part))
            return parsed

        origin = None
        if body.startswith("when "):
            pieces = body[5:].split(" -> ")
            require(len(pieces) == 2, "expected when conditions -> effects")
            guards = read_guards(pieces[0])
            writes = calls(pieces[1])
        else:
            require(not is_template and body.startswith("= "), "expected a rule body")
            application, more_writes, extra_writes = body[2:].partition(" also ")
            invocation, separator, extra = application.partition(" when ")
            origin, args = call(invocation)
            require(origin in self.templates, f"unknown template {origin}")
            formal, source_guards, source_writes = self.templates[origin]
            self.terms(args, formal.values(), env)
            substitutions = dict(zip(formal, args))

            def expand(instructions):
                expanded = []
                for op, operands in instructions:
                    if op in ("is", "set"):
                        actual = list(operands)
                        if len(actual) == 3:
                            actual[1] = substitutions.get(actual[1], actual[1])
                    else:
                        actual = [substitutions.get(arg, arg) for arg in operands]
                    expanded.append((op, actual))
                return expanded

            guards = expand(source_guards)
            if separator:
                guards.extend(read_guards(extra))
            writes = expand(source_writes) + (calls(extra_writes) if more_writes else [])
        conditions = [g for op, args in guards for g in self.instructions(op, args, env, mechanism=not is_template)]
        conditions.extend(counts)
        effects = [e for op, args in writes for e in self.instructions(op, args, env, True, mechanism=not is_template)]
        if is_template:
            self.templates[name] = (params, guards, writes)
        else:
            rid = len(self.rules) + 1
            self.rules[name] = (template(rid, binders, unique(conditions), unique(effects)), origin)
            self.rule_parameters[name] = list(params)
            entity_ops = [op for op in conditions if op[0] not in (0, 7, COUNT_MEMBERS)] + [op for op in effects if op[0] in (1, 2)]
            used = {i for op in entity_ops
                    for var, i in (op[1:] if op[0] in (4, 9) else op[-1]) if var}
            used.update(i for count in counts for atom in count[2] for var, i in atom[2] if var == 1)
            for i, arg in enumerate(params):
                if i not in used:
                    self.diagnostics.append(f"rule {name}: unused parameter {arg}")

    def statement(self, line):
        if match := re.fullmatch(rf"model ({NAME})", line):
            require(not self.name, "duplicate model")
            self.name = match[1]
        elif line == "use occupancy":
            self.imports_occupancy = True
            self.read((LIBRARY / "occupancy.mol").read_text(encoding="utf-8"), "occupancy.mol")
        elif match := re.fullmatch(rf"(entities|actors|sites) ({NAME})\s*=\s*(.+)", line):
            kind = {"entities": "entity", "actors": "actor", "sites": "site"}[match[1]]
            group, members = match[2], names(match[3])
            self.unused(group)
            self.groups[group] = (3 + len(self.groups), kind, members)
            for member in members:
                self.entity(member, kind)
        elif match := re.fullmatch(rf"track ({NAME})\s*=\s*(.+)", line):
            track, sites = match[1], names(match[2])
            self.entity(track, "track")
            self.terms(sites, ["site"] * len(sites), {})
            used = {s for path in self.tracks.values() for s in path}
            require(len(set(sites)) == len(sites) and used.isdisjoint(sites), "repeated track site")
            self.tracks[track] = sites
        elif line.startswith("open static "):
            self.statement(line[5:])
            self.open_relations.add(next(reversed(self.relations)))
        elif line.startswith(("static ", "dynamic ")):
            mode, signature = line.split(" ", 1)
            signature, *constraints = re.split(r"\s+key(?=\()", signature)
            name, groups = call(signature)
            self.unused(name)
            require(name not in BUILTIN_CALLS, f"reserved predicate name {name}")
            require(mode == "dynamic" or not constraints, f"static relation {name} does not accept keys")
            for group in groups:
                require(group in self.groups, f"unknown group {group}")
            rid, = self.allocate_relations(1)
            self.relations[name] = (rid, groups)
            if mode == "dynamic":
                keys = []
                for constraint in constraints:
                    require(re.fullmatch(r"\(\s*\d+(?:\s*,\s*\d+)*\s*\)", constraint), "expected key(1) or key(1,2)")
                    positions = [int(i) - 1 for i in constraint[1:-1].split(",")]
                    require(len(set(positions)) == len(positions) and all(0 <= i < len(groups) for i in positions),
                            f"invalid key positions for {name}")
                    keys.append(sorted(positions))
                self.dynamic_keys[name] = unique(keys)
        elif line.startswith(("fact ", "deny ", "unknown ")):
            mode, items = line.split(" ", 1)
            tables = {"fact": self.static_facts, "deny": self.denied_facts, "unknown": self.unknown_facts}
            for op, args in calls(items):
                require(op in self.relations and op not in self.dynamic_keys, f"fact expects a declared static relation, got {op}")
                require(mode == "fact" or op in self.open_relations, f"{mode} requires open static {op}")
                guard, = self.instructions(op, args, {})
                _, rid, terms = guard
                atom = rid, tuple(entity for _, entity in terms)
                require(not any(atom in table for k, table in tables.items() if k != mode),
                        f"contradictory declaration for {op}({', '.join(args)})")
                tables[mode].add(atom)
        elif match := re.fullmatch(rf"counter ({NAME}) of ({NAME}) unit ({NAME}) max (\d+)( readonly)?", line):
            name, owner, unit, maximum, readonly = match.groups()
            self.unused(name)
            require(owner in self.entities, f"unknown counter owner {owner}")
            self.counters[name] = Counter(len(self.counters) + 1, self.entities[owner][0], unit, natural(maximum), bool(readonly))
        elif match := re.fullmatch(rf"state ({NAME}) of ({NAME})(\s+readonly)?\s*=\s*(.+)", line):
            name, owner, readonly, values = match[1], match[2], match[3], names(match[4])
            self.unused(name)
            require(len(set(values)) == len(values), "duplicate state value")
            if owner in self.groups:
                require(not readonly, "readonly state requires a single entity as owner")
                markers = self.allocate_relations(max(1, len(values) - 1))
                self.fields[name] = StateField(owner, values, markers)
            else:
                require(owner in self.entities, f"unknown state owner {owner}")
                self.slots[name] = (len(self.slots) + 1, owner, values)
                if readonly:
                    self.readonly_slots.add(name)
        elif line.startswith("initial "):
            raw = line[8:]
            if raw.startswith("case "):
                start = Initial()
                self.alternatives.append(start)
                if raw[5:] != "default":
                    self.read_initial(raw[5:], start)
            else:
                self.read_initial(raw, self.initial)
        elif match := re.fullmatch(rf"predicate ({NAME})\(([^()]*)\)\s*=\s*(.+)", line):
            name, raw, body = match.groups()
            self.unused(name)
            require(name not in BUILTIN_CALLS | {"count", "occurs", "latest", "initial"},
                    f"reserved predicate name {name}")
            params = parameters(raw)
            env, _ = self.parameter_env(params)
            guards = []
            for (op, args), _ in self.condition_calls(body):
                require(op != name, f"recursive predicate {name}")
                guards.extend(self.instructions(op, args, env))
            self.predicates[name] = (params, unique(guards))
        elif match := re.fullmatch(rf"(template|rule) ({NAME})(?:\(([^()]*)\))? (.+)", line):
            self.rule(match[2], parameters(match[3]), match[4], match[1] == "template")
        elif match := re.fullmatch(rf"property ({NAME})(?:\(([^()]*)\))?\s*=\s*(.+)", line):
            from response import parse_property
            self.unused(match[1])
            self.properties[match[1]] = parse_property(self, *match.groups())
        elif match := re.fullmatch(r"#discover (conservation|invariants|dependencies)", line):
            if match[1] not in self.discoveries:
                self.discoveries.append(match[1])
        elif match := re.fullmatch(rf"#obligations ({NAME})", line):
            if match[1] not in self.obligations:
                self.obligations.append(match[1])
        elif (match := re.fullmatch(rf"(theorem|invariant|always) ({NAME})\s*=\s*(.+)", line)) and (
                "%" in match[3] or (match[1] == "theorem" and match[3].startswith("when "))):
            from arithmetic_v2 import parse_numeric
            self.unused(match[2])
            self.numeric_properties[match[2]] = parse_numeric(self, match[2], match[3])
        elif match := re.fullmatch(rf"theorem ({NAME})\s*=\s*(.+)", line):
            from induction import parse_theorem
            name, body = match.groups()
            self.unused(name)
            self.theorems[name] = parse_theorem(self, name, body)
        elif match := re.fullmatch(rf"lemma ({NAME})\s*=\s*(.+?)\s+by linear using (.+)", line):
            name, body, raw = match.groups()
            self.unused(name)
            premises = names(raw)
            require(len(set(premises)) == len(premises), "duplicate lemma premise")
            for premise in premises:
                require(premise in self.theorems or premise in self.invariants, f"unknown or forward premise {premise}")
                if premise in self.invariants:
                    binders, tests = self.invariants[premise]
                    require(premise not in self.invariant_parts and not binders and len(tests) == 1
                            and tests[0][0] == 7 and tests[0][1] != 0,
                            f"expected a single linear premise, got {premise}")
            self.property(name, None, body)
            guards = self.invariants[name][1]
            require(name not in self.invariant_parts and len(guards) == 1 and guards[0][0] == 7 and guards[0][1] != 0,
                    "lemma requires a single linear equality or inequality")
            self.lemma_premises[name] = tuple(premises)
        elif line.startswith("lemma "):
            raise ValueError("expected lemma NAME = comparison by linear using PREMISE[, PREMISE]")
        elif match := re.fullmatch(rf"#(dependencies|assumptions|evidence)\s+({NAME})", line):
            kind, name = match.groups()
            require(name in self.queries or name in self.invariants or name in self.theorems,
                    f"unknown dependency target {name}")
            if (kind, name) not in self.directives:
                self.directives.append((kind, name))
        elif match := re.fullmatch(rf"(query(?: (?:any|each))?|each possible|possible|inevitable) "
                                   rf"({NAME})(?:\(([^()]*)\))?\s*=\s*(.+)", line):
            mode, name, params, body = match.groups()
            quantifier = {"query any": "any", "query each": "each", "possible": "any",
                          "each possible": "each"}.get(mode)
            self.unused(name)
            goal, sep, interventions = body.partition(" without ")
            goal = goal.strip()
            disabled = []
            if re.fullmatch(NAME, goal):
                require(goal in self.queries, f"unknown query target {goal}")
                target, previous_bans = self.queries[goal]
                if mode.startswith("query"):
                    require(sep and not previous_bans, "reference a baseline query target followed by without")
                else:
                    disabled = previous_bans.copy()
                require(params is None, "a referenced query inherits its target parameters")
                inherited = self.query_quantifiers[goal]
                if mode.startswith("query"):
                    require(quantifier is None or int(quantifier == "each") == inherited,
                            "a referenced query inherits its initial quantifier")
                self.query_quantifiers[name] = inherited if quantifier is None else int(quantifier == "each")
                self.target_parameters[name] = self.target_parameters[goal]
                conditions = self.query_conditions[goal]
            else:
                self.query_quantifiers[name] = int(quantifier == "each")
                target, conditions = self.target(name, params, goal)
            if mode == "inevitable":
                from temporal_bindings import HISTORY_OPS
                require(not any(g[0] in HISTORY_OPS for g in target[1]), "inevitable requires a current-state goal")
                self.inevitable.append(name)
            for item in re.split(r",(?![^()]*\))", interventions) if sep else ():
                label, _ = self.intervention(item)
                disabled.append(label)
            self.queries[name] = (target, sorted(set(disabled)))
            self.query_conditions[name] = conditions
        elif match := re.fullmatch(rf"(invariant|always|never) ({NAME})(?:\(([^()]*)\))?\s*=\s*(.+)", line):
            mode, name, params, goal = match.groups()
            self.unused(name)
            self.property(name, params, goal, forbid=mode == "never")
        elif match := re.fullmatch(rf"expect (reachable|unreachable) ({NAME})(?: when initial (.+))?", line):
            verdict, query, scope = match.groups()
            require(query in self.queries, f"unknown query {query}")
            require(query not in self.inevitable, "expect reachable/unreachable requires a possible query, not inevitable")
            if scope is None:
                require(query not in self.expectations, f"duplicate expectation for {query}")
                self.expectations[query] = verdict
            else:
                guards = self.initial_conditions(scope)
                require(not any(n == query and existing == guards for n, _, _, existing in self.scoped_expectations),
                        f"duplicate initial expectation for {query}")
                self.scoped_expectations.append((query, verdict, scope, guards))
        elif match := re.fullmatch(rf"source ({NAME})\s*=\s*(.+)", line):
            name, metadata = match.groups()
            self.unused(name)
            self.sources[name] = source_record(len(self.sources) + 2, metadata)
        elif match := re.fullmatch(rf"claim ({NAME}) ({NAME}) ({NAME}) (rule|fact|entity)\s+"
                                   rf"({NAME}(?:\s*\([^()]*\))?)(?:\s+when\s+(.+))?", line):
            source, kind, stance, category, value, conditions = match.groups()
            require(source in self.sources, f"unknown source {source}")
            require(kind in KINDS and stance in STANCES, "unknown evidence kind or stance")
            scope = self.claim_scope(conditions) if conditions else ()
            if category == "rule":
                require(value in self.rules, f"unknown claim rule {value}")
                target = ("rule", value)
            elif category == "entity":
                require(value in self.entities, f"unknown claim entity {value}")
                target = [0, self.entities[value][0]]
            else:
                op, args = call(value)
                require(op in self.relations or op == "bound", f"unknown claim relation {op}")
                guard, = self.instructions(op, args, {})
                target = [2, guard[1], [i for _, i in guard[2]]]
            claim = (source, kind, stance, target, scope)
            if claim not in self.citations:
                self.citations.append(claim)
        elif line.startswith("project "):
            raise ValueError("select the view in the scene or with 'check --contacts QUERY'")
        else:
            raise ValueError("unrecognized declaration")

    def property(self, name, params, goal, *, forbid=False):
        negative = re.fullmatch(r"not\s*\((.+)\)", goal)
        if forbid or negative:
            self.invariants[name], self.query_conditions[name] = self.target(name, params, goal if forbid else negative[1])
            return
        target, conditions = self.target(name, params, goal)
        parts = []
        variables = self.target_parameters[name]
        for binders, names, guard, text in violation_targets(self, target, variables, conditions):
            part = name if not parts else f"{name}.{len(parts) + 1}"
            parts.append(part)
            self.target_parameters[part] = names
            self.invariants[part] = [binders, [guard]]
            self.query_conditions[part] = [(guard, text)]
        if len(parts) > 1:
            self.invariant_parts[name] = parts

    def claim_scope(self, raw):
        values = {}
        for op, args in calls(raw):
            require(op == "is" and len(args) == 2 and args[0] in self.readonly_slots,
                    "claim condition requires is(readonly_state, value)")
            guard, = self.instructions(op, args, {})
            _, slot, value = guard
            require(values.setdefault(slot, value) == value, f"conflicting claim conditions for {args[0]}")
        return tuple(sorted(values.items()))

    def read_initial(self, raw, start):
        for item in raw.split("&"):
            if match := re.fullmatch(rf"({NAME})\s*=\s*(\d+)", item.strip()):
                name, amount = match.groups()
                require(name in self.counters, f"unknown counter {name}")
                value = natural(amount)
                require(value <= self.counters[name].maximum, f"initial count exceeds maximum for {name}")
                require(start.counts.setdefault(name, value) == value, f"conflicting initial count for {name}")
                continue
            op, args = expression(item)
            if op in self.dynamic_keys:
                guard, = self.instructions(op, args, {})
                start.facts.append([guard[1], [value for _, value in guard[2]]])
                continue
            if op == "is":
                name = args[0]
                if name in self.fields:
                    _, term, value = self.field_value(args, {})
                    owner = term[1]
                else:
                    condition, = self.instructions(op, args, {})
                    value = condition[2]
                    owner = self.entities[self.slots[name][1]][0]
                previous = start.values.setdefault((name, owner), value)
                require(previous == value, f"conflicting initial values for {name} on {owner}")
                continue
            require(op == "bound", "expected an initial state value, counter assignment or dynamic fact")
            condition, = self.instructions(op, args, {}, mechanism=True)
            who, where = condition[2]
            fact = [CONTACT, [who[1], where[1]]]
            require(all(pair[0] != who[1] and pair[1] != where[1] for rel, pair in start.facts if rel == CONTACT),
                    f"initial occupancy conflict at {', '.join(args)}")
            start.facts.append(fact)

    def initial_states(self):
        states = []
        for case in self.alternatives or [Initial()]:
            values = self.initial.values | case.values
            counts = self.initial.counts | case.counts
            facts = self.initial.facts + case.facts
            for (name, owner), value in values.items():
                if value and name in self.fields:
                    facts.append([self.fields[name].relations[value - 1], [owner]])
            slots = [values.get((name, self.entities[owner][0]), 0) for name, (_, owner, _) in self.slots.items()]
            states.append([slots, unique(facts), [counts.get(name, 0) for name in self.counters]])
        return unique(states)

    def read(self, source, filename):
        read_declarations(self, source, filename)

    def package(self):
        require(self.name and self.entities, "model and at least one entity required")
        def ids(members):
            return [self.entities[member][0] for member in members]

        sorts, relations = [], []
        roles = {kind for _, kind in self.entities.values()}
        if self.uses_occupancy or (self.imports_occupancy and {"actor", "site"} <= roles):
            for sort_id, kind in ((ALL_ACTORS, "actor"), (ALL_SITES, "site")):
                members = [i for i, role in self.entities.values() if role == kind]
                require(members, f"occupancy requires at least one {kind}")
                sorts.append([sort_id, members])
            relations.append([CONTACT, [ALL_ACTORS, ALL_SITES], 1, [[0], [1]]])
        sorts.extend([i, sorted(ids(members))] for i, _, members in self.groups.values())
        tracks = [[self.entities[t][0], ids(sites)] for t, sites in self.tracks.items()]
        records, self.compiled_rules = lower_rules(self.rules, {i: set(s) for i, s in sorts}, tracks)
        for f in self.fields.values():
            sort_id = self.groups[f.group][0]
            relations.extend([rid, [sort_id], 1, []] for rid in f.relations)
        relations.extend([rid, [self.groups[g][0] for g in groups], int(name in self.dynamic_keys), self.dynamic_keys.get(name, [])]
                         for name, (rid, groups) in self.relations.items())
        counters = [[c.id, c.owner, c.unit, c.maximum, int(c.readonly)] for c in self.counters.values()]
        core = skel(ids(self.entities), sorts, sorted(relations), counter=counters, static=self.static_facts,
                    tracks=tracks, templates=records)
        core[7][1] = self.initial_states()
        core[0][0] = [[i, 0 if kind in ("entity", "actor") else 3, name]
                      for name, (i, kind) in self.entities.items()]
        for name, (slot, owner, values) in self.slots.items():
            core[0][1].append([slot, 0, list(range(len(values)))])
            core[0][2].append([slot, self.entities[owner][0], name, slot, int(name in self.readonly_slots)])
        core[0][3] = [[1, 0, self.name, "author-declared mechanism assumption", []]]
        sources = [symbol_source(self.name, self.symbols())]
        claims = [[r[1], 1, 1, [1, r[1]], 0] for r in core[8]]
        sources.extend(self.sources.values())
        lower_evidence(self, core, claims)
        package = model_package(core, sources=sources, claims=claims)
        checked, _, _ = assemble(package, {})
        if self.open_relations:
            from open_world import family
            return family(self, package), None
        return package, Engine(checked)

    def symbols(self):
        variants = {name: [] for name in self.rules}
        for rid, (name, terms) in self.compiled_rules.items():
            identity = [V(i) for i in range(len(self.rule_parameters[name]))]
            variants[name].append([rid] if terms == identity else [rid, terms])
        symbols = {
            "version": 1,
            "groups": [[i, name, kind] for name, (i, kind, _) in self.groups.items()],
            "slots": [[slot, name, values] for name, (slot, _, values) in self.slots.items()],
            "fields": [[name, self.groups[f.group][0], f.values, f.relations] for name, f in self.fields.items()],
            "rules": [[name, self.rule_parameters[name], variants[name]] for name in self.rules],
        }
        symbols["relations"] = [[rid, name, [self.groups[g][0] for g in groups]]
                                for name, (rid, groups) in self.relations.items()]
        symbols["counters"] = [[counter.id, name] for name, counter in self.counters.items()]
        return symbols


def compile_file(path):
    path = Path(path)
    model = AuthorModel()
    model.read(path.read_text(encoding="utf-8"), path)
    package, engine = model.package()
    return model, package, engine
