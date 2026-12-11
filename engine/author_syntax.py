"""Source-only constructs. Predicates lower to existing typed MolIR instructions."""

import re
from hashlib import sha256
from pathlib import Path


MODULE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", re.ASCII)


def declarations(source):
    """Join indented continuations and retain the declaration's start for diagnostics."""
    pending = None
    for number, raw in enumerate(source.splitlines(), 1):
        text = raw.expandtabs()
        stripped = text.strip()
        if re.match(r"#(?:dependencies|assumptions|evidence|discover|obligations)(?:\s|$)", stripped):
            line = "#" + stripped[1:].partition("#")[0].strip()
        else:
            line = stripped if stripped.startswith("source ") else text.partition("#")[0].strip()
        if not line:
            continue
        depth = len(text) - len(text.lstrip())
        if pending:
            first, indent, previous = pending
            if depth > indent and (previous.endswith(("=", "->", "&", ",", "+", " when"))
                                   or previous.count("(") > previous.count(")")
                                   or line.startswith(("&", "->", "+", "when ", "by ", "without ", "also ", "then ",
                                                      "implies ", "eventually ", "until ", "leads_to ", "via "))):
                pending = first, indent, previous + " " + line
                continue
            yield first, previous
        pending = number, depth, line
    if pending:
        yield pending[0], pending[2]


def read_declarations(model, source, filename, *, allow_refine=True):
    """Only a dotted name beneath the main model's directory can introduce a module."""
    root = Path(filename).resolve().parent
    active = []

    loaded = {}

    def load(name):
        if not MODULE.fullmatch(name):
            raise ValueError(f"expected a local dotted module name, got {name!r}")
        path = root.joinpath(*name.split(".")).with_suffix(".mol")
        try:
            resolved = path.resolve(strict=True)
            if root not in resolved.parents or resolved.suffix != ".mol" or not resolved.is_file():
                raise ValueError(f"module {name} must be a .mol file under the model directory")
            key = resolved.relative_to(root).as_posix()
            if key in active:
                raise ValueError("import cycle: " + " -> ".join(active + [key]))
            if key in loaded:
                return key, loaded[key]
            if len(active) >= 64:
                raise ValueError("import nesting exceeds 64 modules")
            data = resolved.read_bytes()
        except (OSError, RuntimeError) as error:
            raise ValueError(f"cannot import {name}: {error}") from None
        digest = sha256(data).hexdigest()
        if model.import_digests.setdefault(key, digest) != digest:
            raise ValueError(f"module {name} changed during compilation")
        loaded[key] = data.decode("utf-8")
        return key, loaded[key]

    included = set()

    def include(name):
        key, text = load(name)
        if key not in included:
            active.append(key)
            try:
                visit(text, key, True)
            finally:
                active.pop()
            included.add(key)

    def visit(text, origin, library=False):
        for number, line in declarations(text):
            try:
                if not library and (line.startswith("use ") and line != "use occupancy"
                                    or line.startswith("import ") and " as " in line):
                    from mechanism_modules import instantiate_mechanism
                    instantiate_mechanism(model, line, load)
                elif not library and line.startswith("refine "):
                    if not allow_refine:
                        raise ValueError("nested refinement declarations are not allowed")
                    from refinement import register_refinement
                    register_refinement(model, line, root, load)
                elif line.startswith("import "):
                    include(line[7:].strip())
                elif library and not line.startswith(("template ", "predicate ")):
                    raise ValueError("modules may contain only imports, predicates and templates")
                else:
                    model.statement(line)
            except ValueError as error:
                raise ValueError(f"{origin}:{number}: {error}") from None

    visit(source, filename)


def instantiate(model, name, args, env):
    """Substitute only variable operands, never enum labels, relation names or IDs."""
    parameters, guards = model.predicates[name]
    if len(args) != len(parameters):
        raise ValueError(f"predicate {name} expects {len(parameters)} arguments, got {len(args)}")
    try:
        terms = [model.group_term(arg, group, env) for arg, group in zip(args, parameters.values())]
    except ValueError as error:
        raise ValueError(f"predicate {name}: {error}") from None

    def substitute(operands):
        return [terms[index] if variable else [0, index] for variable, index in operands]

    result = []
    for guard in guards:
        op = guard[0]
        if op in (0, 7):  # fixed state or counter test
            result.append(guard)
        elif op in (2, 3, 8):  # relation, negated relation, vacant key
            result.append([*guard[:-1], substitute(guard[-1])])
        elif op in (4, 9):  # track successor or entity inequality
            result.append([op, *substitute(guard[1:])])
        else:
            raise ValueError(f"unsupported condition in predicate {name}")
    return result


def violation_targets(model, target, variables, conditions):
    """Lower each conjunct's negation to an ordinary existential reachability query."""
    from author import ALL_ACTORS, ALL_SITES, CONTACT, C, V
    from author_counts import COMPARISONS
    from member_count import OP as COUNT_MEMBERS

    inverse = (1, 0, 5, 4, 3, 2)
    for atom in target[1]:
        source = next(text for guard, text in conditions if guard == atom)
        text = f"not ({source})"
        binders, names = list(target[0]), list(variables)
        op = atom[0]
        if op in (7, COUNT_MEMBERS):
            test = atom.copy()
            index = 1 if op == 7 else 3
            test[index] = inverse[test[index]]
            if re.search(r"==|!=|<=|>=|<|>", source):
                text = re.sub(r"==|!=|<=|>=|<|>", COMPARISONS[test[index]], source, count=1)
            yield binders, names, test, text
        elif op in (2, 3):
            yield binders, names, [5 - op, *atom[1:]], text
        elif op == 0:
            _, slot, value = atom
            field, owner, values = next((key, who, values) for key, (i, who, values) in model.slots.items()
                                        if i == slot)
            if len(values) == 1:
                # A one-valued slot can never differ. Use a well-typed false condition.
                term = C(model.entities[owner][0])
                yield binders, names, [9, term, term], text
            for other, label in enumerate(values):
                if other != value:
                    yield binders, names, [0, slot, other], f"is({field}, {label})"
        elif op == 8:
            _, relation, key_index, terms = atom
            if relation == CONTACT:
                groups = [ALL_ACTORS, ALL_SITES]
                key = [key_index]
            else:
                rel, types = next((n, groups) for n, (rid, groups) in model.relations.items() if rid == relation)
                groups = [model.groups[t][0] for t in types]
                key = model.dynamic_keys[rel][key_index]
            fixed = dict(zip(key, terms))
            args = []
            for i, sort in enumerate(groups):
                if i in fixed:
                    args.append(fixed[i])
                else:
                    args.append(V(len(binders)))
                    binders.append(sort)
                    names.append(f"witness.{i + 1}")
            yield binders, names, [2, relation, args], text
        else:
            raise ValueError(f"cannot complement {source!r} as a state condition; "
                             "use never NAME = forbidden_conditions to specify a violation")
