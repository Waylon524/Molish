"""Port-typed instances. Resolve names in a fresh scope, sharing only the declared IDs."""

from dataclasses import replace
import re

from author_counts import natural
from molir import dg, pack, pack_state_query
from solver import bounded

ID = r"[A-Za-z_][A-Za-z_0-9]*"


def bindings(raw, *, expressions=False):
    result = {}
    for pair in raw.split(",") if raw.strip() else ():
        key, sep, value = pair.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not re.fullmatch(ID, key) or key in result or not value:
            raise ValueError(f"expected distinct formal=value bindings, got {pair!r}")
        if not expressions and not re.fullmatch(rf"{ID}|[0-9]+", value):
            raise ValueError(f"invalid port value {value!r}")
        result[key] = value
    return result


def instantiate_mechanism(model, declaration, load):
    from author import AuthorModel, names
    from author_syntax import declarations

    match = re.fullmatch(rf"(?:use|import) ([^ ]+) as ({ID})\s*\((.*)\)", declaration)
    if not match:
        raise ValueError("expected use module.path as instance(Port=Value)")
    path, alias, raw = match.groups()
    model.unused(alias)
    if alias in model.mechanisms:
        raise ValueError(f"duplicate module instance {alias}")
    args = bindings(raw)
    key, source = load(path)
    lines = iter(declarations(source))
    _, header = next(lines, (0, ""))
    match = re.fullmatch(rf"module ({ID})", header)
    if not match:
        raise ValueError(f"{key}: expected module NAME")
    host_name = alias + "__self"
    scope = AuthorModel()
    instance = {"definition": match[1], "file": key, "ports": {}, "parameters": {},
                "locals": {}, "rules": [], "guarantees": []}
    used = set()

    def declare(name):
        if name in used:
            raise ValueError(f"duplicate module name {name}")
        used.add(name)
        return f"{alias}__{name}"

    def port(name):
        declare(name)
        if name not in args:
            raise ValueError(f"missing port {name}")
        actual = args[name]
        if actual in instance["ports"].values():
            raise ValueError(f"two ports in {alias} cannot alias {actual}")
        instance["ports"][name] = actual
        return actual

    def owner():
        if host_name not in scope.entities:
            model.entity(host_name, "entity")
            scope.entities[host_name] = model.entities[host_name]
        return host_name

    def constants(text):
        # Only $-prefixed parameter tokens are substituted. Never replace enum labels.
        def number(match):
            name = match[1]
            if name not in instance["parameters"]:
                raise ValueError(f"unknown natural parameter {name}")
            return str(instance["parameters"][name])
        return re.sub(rf"\$({ID})\b", number, text)

    def statement(line):
        if match := re.fullmatch(rf"param ({ID})", line):
            name = match[1]
            declare(name)
            if name not in args:
                raise ValueError(f"missing parameter {name}")
            instance["parameters"][name] = natural(args[name])
        elif match := re.fullmatch(rf"port counter ({ID}) unit ({ID})( readonly)?", line):
            name, unit, read = match.groups()
            actual = port(name)
            counter = model.counters.get(actual)
            if counter is None or counter.unit != unit or counter.readonly and not read:
                raise ValueError(f"port {name} expects a {'readable' if read else 'writable'} {unit} counter")
            scope.counters[name] = replace(counter, readonly=bool(read))
        elif match := re.fullmatch(rf"port state ({ID})( readonly)?\s*=\s*(.+)", line):
            name, read, labels = match.groups()
            actual = port(name)
            slot = model.slots.get(actual)
            if slot is None or slot[2] != names(labels) or actual in model.readonly_slots and not read:
                raise ValueError(f"state port {name} requires the declared access and ordered values {labels}")
            scope.slots[name] = slot
            scope.entities[slot[1]] = model.entities[slot[1]]
            if read:
                scope.readonly_slots.add(name)
        elif match := re.fullmatch(rf"local (counter|state) ({ID})\s*(.+)", line):
            kind, name, tail = match.groups()
            actual = declare(name)
            model.statement(f"{kind} {actual} of {owner()} {constants(tail)}")
            instance["locals"][name] = actual
            if kind == "counter":
                scope.counters[name] = model.counters[actual]
            else:
                scope.slots[name] = model.slots[actual]
                if actual in model.readonly_slots:
                    scope.readonly_slots.add(name)
        elif match := re.fullmatch(rf"rule ({ID}) (when .+)", line):
            name, body = match.groups()
            actual = declare(name)
            model.unused(actual)
            scope.rule(name, {}, constants(body), False)
            record, _ = scope.rules[name]
            if any(g[0] not in (0, 7) for g in record[3]) or any(e[0] not in (0, 3) for e in record[4]):
                raise ValueError("module rules require fixed state or counter operands")
            record[1] = len(model.rules) + 1
            model.rules[actual] = (record, None)
            model.rule_parameters[actual] = []
            instance["rules"].append(actual)
        elif match := re.fullmatch(rf"guarantee ({ID})\s*=\s*(.+)", line):
            name, body = match.groups()
            actual = declare(name)
            model.unused(actual)
            scope.property(name, None, constants(body))
            if name in scope.invariant_parts:
                raise ValueError("split a guarantee into single comparisons or use not (forbidden conjunction)")
            target = scope.invariants[name]
            if target[0] or not target[1] or any(g[0] not in (0, 7) for g in target[1]):
                raise ValueError("guarantees require fixed state or counter tests")
            # Only the displayed condition text needs author names. The typed guards
            # already use the host's port IDs. Preserve the second argument of is().
            labels = instance["ports"] | instance["locals"]
            def display(guard, text):
                if guard[0] == 0:
                    slot = next(k for k, (i, _, _) in scope.slots.items() if i == guard[1])
                    return f"is({labels[slot]}, {scope.slots[slot][2][guard[2]]})"
                return re.sub(rf"\b{ID}\b", lambda m: labels.get(m[0], m[0]), text)
            model.invariants[actual] = target
            model.query_conditions[actual] = [(g, display(g, t)) for g, t in scope.query_conditions[name]]
            model.target_parameters[actual] = []
            instance["guarantees"].append(actual)
        else:
            raise ValueError("expected a typed port, param, local, rule or guarantee")

    for number, line in lines:
        try:
            statement(line)
        except ValueError as error:
            raise ValueError(f"{key}:{number}: {error}") from None
    extra = args.keys() - instance["ports"].keys() - instance["parameters"].keys()
    if extra:
        raise ValueError(f"unknown ports or parameters: {', '.join(sorted(extra))}")
    if not instance["rules"]:
        raise ValueError(f"{key}: module declares no rules")
    model.mechanisms[alias] = instance


def _isolated(package, engine, target, forbidden, max_checks, max_initials):
    from author_verify import verify_certificate
    limits = [len(engine.start) if max_initials is None else max_initials, 1024, max_checks, 65536]
    question = pack_state_query(dg(package), 0, target, forbidden, limits)
    outcome = bounded(engine, 0, target, limits, forbidden, compact=True)
    result = pack(2, [dg(package), dg(question), *outcome])
    _, verdict = verify_certificate(package, question, result)
    return {"status": {"NO": "PASS", "YES": "FAIL", "UNKNOWN": "UNKNOWN"}[verdict],
            "queryCbor": question.hex(), "resultCbor": result.hex()}


def module_reports(model, package, engine, report, *, max_checks, max_initials):
    """Validate contracts in isolation and reuse only results from the full composition."""
    output = {}
    for alias, definition in model.mechanisms.items():
        names = [name for name in definition["guarantees"] if name in report["invariants"]]
        foreign = [[0, rid] for rid, (name, _) in sorted(model.compiled_rules.items())
                   if name not in definition["rules"]]
        checks = {}
        for name in names:
            local = _isolated(package, engine, model.invariants[name], foreign, max_checks, max_initials)
            combined = report["invariants"][name]
            details = {"isolated": local, "composed": combined["status"]}
            if local["status"] == "PASS" and combined["status"] == "FAIL":
                events = combined["violation"]["events"]
                details["interferingTrace"] = [event["rule"] for event in events]
            checks[name] = details
        statuses = {row["composed"] for row in checks.values()}
        status = next((s for s in ("FAIL", "UNKNOWN", "PASS") if s in statuses), "NO_GUARANTEES")
        output.setdefault("modules", {})[alias] = {**definition, "guarantees": checks, "status": status}
    if model.refinements:
        from refinement import check_refinement
        output["refinements"] = {name: check_refinement(package, record, max_checks=max_checks,
                                                          max_initials=max_initials)
                                 for name, record in model.refinements.items()}
    return output


def module_lines(report):
    for alias, instance in report.get("modules", {}).items():
        yield f"module {alias}: {instance['status']} ({instance['definition']})"
        for name, entry in instance["guarantees"].items():
            yield f"  {name}: isolated {entry['isolated']['status']}, composed {entry['composed']}"
            if entry.get("interferingTrace"):
                yield "    interference: " + " -> ".join(entry["interferingTrace"])
    for name, item in report.get("refinements", {}).items():
        yield f"refinement {name}: {item['status']} ({item.get('reason', 'all reachable steps')})"
