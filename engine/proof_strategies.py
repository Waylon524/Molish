"""Dispatch optional proof search. Every accepted candidate has a separate certificate checker."""

from dataclasses import replace

from arithmetic_v2 import discover, numeric_case, prove_numeric
from author_counts import COMPARISONS
from population_symmetry import population_case


def strategy(context, target, forbid, allowed):
    linear = context.strategy(target[1], allowed)

    def attempt(start, remaining):
        if linear:
            result, usage = linear(start, remaining)
            if result is not None:
                return result, usage
        usage = dict(states=0, checks=0, ruleBindingsTested=0, targetBindingsTested=0)
        for search in (numeric_case, population_case):
            result = search(context.engine, start, target, forbid, remaining)
            if result is not None:
                kind, proof, usage["states"], usage["checks"] = result
                return (kind, proof), usage
        return None, usage
    return attempt


def with_discoveries(model, engine, extra, max_checks):
    """Give suggestions fresh names, then pass them through the normal proof pipeline."""
    kinds = sorted(set(model.discoveries).union(extra))
    if not kinds:
        return model, None
    result = discover(engine, kinds, max_checks=max_checks)
    result["kinds"] = kinds
    model = replace(model, theorems=model.theorems.copy(), numeric_properties=model.numeric_properties.copy())
    for field, key, table in (("records", "theorems", model.theorems),
                              ("properties", "numericProperties", model.numeric_properties)):
        result[key] = []
        for record in result.pop(field):
            base = name = record[0]
            suffix = 1
            while True:
                try:
                    model.unused(name)
                    break
                except ValueError:
                    suffix += 1
                    name = f"{base}_{suffix}"
            table[name] = [name, *record[1:]]
            result[key].append(name)
    return model, result


def add_properties(model, package, engine, report, discovery, max_checks, max_initials, explainer):
    if model.numeric_properties:
        report["numericProperties"] = {
            name: prove_numeric(package, engine, record, max_checks=max_checks, max_initials=max_initials)
            for name, record in model.numeric_properties.items()}
    if discovery is not None:
        report["discovery"] = discovery
        statements = discovery["statements"] = {}
        for name in discovery["theorems"]:
            _, op, expr = model.theorems[name]
            text = explainer().linear_text(expr)
            statements[name] = f"{text} {COMPARISONS[op]} initial({text})"
        for name in discovery["numericProperties"]:
            _, _, expr, divisor, residue = model.numeric_properties[name]
            statements[name] = f"{explainer().linear_text(expr)} % {divisor} == {residue}"
        resources = {("counter", c.id): n for n, c in model.counters.items()}
        resources.update({("slot", sid): n for n, (sid, _, _) in model.slots.items()})
        resources.update({("relation", rid): n for n, (rid, _) in model.relations.items()})
        resources.update({("relation", rid): n for n, f in model.fields.items() for rid in f.relations})
        for row in discovery["dependencies"]:
            row["resourceName"] = resources.get(tuple(row["resource"]), "bound")
            row["readerName"] = model.compiled_rules[row["reader"]][0]
            row["writerNames"] = sorted({model.compiled_rules[r][0] for r in row["potentialWriters"]})
    if model.properties:
        from response import check_property
        report["properties"] = {
            name: check_property(package, engine, record, max_checks=max_checks, max_initials=max_initials)
            for name, record in model.properties.items()}
    if model.mechanisms or model.refinements:
        from mechanism_modules import module_reports
        report.update(module_reports(model, package, engine, report, max_checks=max_checks, max_initials=max_initials))


def property_lines(report):
    if "discovery" in report:
        info = report["discovery"]
        for name, statement in info["statements"].items():
            yield f"{name} = {statement}"
        for row in info["dependencies"]:
            writers = ", ".join(row["writerNames"]) or "no rule"
            yield f"{row['readerName']} reads {row['resourceName']} written by {writers}"
        if not info["complete"]:
            yield f"discovery incomplete ({info['stop']})"
    for name, item in report.get("numericProperties", {}).items():
        yield f"{item['kind']} {name}: {item['status']} ({item.get('stop', str(item['checks']) + ' checks')})"
    if "properties" in report:
        from response import property_lines as describe
        for name, item in report["properties"].items():
            yield from describe(name, item)
    if "modules" in report or "refinements" in report:
        from mechanism_modules import module_lines
        yield from module_lines(report)
