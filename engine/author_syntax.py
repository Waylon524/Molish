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
        line = text.strip() if text.lstrip().startswith("source ") else text.partition("#")[0].strip()
        if not line:
            continue
        depth = len(text) - len(text.lstrip())
        if pending:
            first, indent, previous = pending
            if depth > indent and (previous.endswith(("=", "->", "&", ",", "+", " when"))
                                   or previous.count("(") > previous.count(")")
                                   or line.startswith(("&", "->", "+", "when ", "by ", "without ", "also ", "then "))):
                pending = first, indent, previous + " " + line
                continue
            yield first, previous
        pending = number, depth, line
    if pending:
        yield pending[0], pending[2]


def read_declarations(model, source, filename):
    """Only a dotted name beneath the main model's directory can introduce a module."""
    root = Path(filename).resolve().parent
    active = []

    def include(name):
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
            if key in model.import_digests:
                return
            if len(active) >= 64:
                raise ValueError("import nesting exceeds 64 modules")
            data = resolved.read_bytes()
        except (OSError, RuntimeError) as error:
            raise ValueError(f"cannot import {name}: {error}") from None
        active.append(key)
        try:
            visit(data.decode("utf-8"), key, True)
        finally:
            active.pop()
        model.import_digests[key] = sha256(data).hexdigest()

    def visit(text, origin, library=False):
        for number, line in declarations(text):
            try:
                if line.startswith("import "):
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
