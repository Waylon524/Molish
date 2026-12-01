"""Find possible writers of a ground condition under the query interventions."""

from collections import defaultdict
from math import prod
from finite import match_terms


WRITE_EFFECT = {0: 0, 2: 1, 3: 2}


def writer_restrictions(engine, forbidden):
    disabled = set()
    blocked_values = set()
    excluded = defaultdict(set)
    for entry in forbidden:
        if not isinstance(entry, list) or len(entry) < 2 or type(entry[1]) is not int:
            raise ValueError("UNWRITTEN_INTERVENTION")
        op, resource, *args = entry
        if op == 0 and not args and resource in engine.rules:
            disabled.add(resource)
        elif (op == 1 and len(args) == 1 and type(args[0]) is int
              and resource in engine.slots and args[0] in engine.slots[resource][0]):
            blocked_values.add((resource, args[0]))
        elif op == 2 and len(args) == 1 and type(args[0]) is int:
            continue  # Ignoring compartment restrictions overestimates possible writers.
        elif op == 3 and len(args) == 1 and isinstance(args[0], list) and resource in engine.rules:
            binding = args[0]
            sorts = engine.rules[resource][0]
            if not all(type(v) is int for v in binding) or not engine.binding_in_domain(sorts, binding):
                raise ValueError("UNWRITTEN_INTERVENTION")
            excluded[resource].add(tuple(binding))
        else:
            raise ValueError("UNWRITTEN_INTERVENTION")
    return disabled, blocked_values, excluded


class WriterIndex:
    def __init__(self, engine, forbidden, *, signed=False):
        self.engine = engine
        self.signed = signed
        disabled, self.blocked_values, self.excluded = writer_restrictions(engine, forbidden)
        self.effects = defaultdict(list)
        for rid, (_, _, effects) in engine.rules.items():
            if rid not in disabled:
                for effect in effects:
                    if effect[0] in (0, 1) or (signed and effect[0] == 2):
                        op, resource, value = effect
                        self.effects[op, resource].append((rid, value))

    def atom(self, guard, fixed):
        """Ground a supported positive condition using only forced parameter values."""
        if not isinstance(guard, (list, tuple)) or len(guard) != 3:
            return None
        op, resource, value = guard
        if type(resource) is not int:
            return None
        if op == 0:
            slot = self.engine.slots.get(resource)
            if slot is not None and type(value) is int and value in slot[0]:
                return (op, resource, value)
            return None
        if ((op != 2 and not (self.signed and op == 3))
                or resource not in self.engine.rels or not isinstance(value, (tuple, list))):
            return None
        args = []
        for term in value:
            if not isinstance(term, (tuple, list)) or len(term) != 2 or type(term[1]) is not int:
                return None
            kind, index = term
            if kind == 0:
                args.append(index)
            elif kind == 1 and index in fixed:
                args.append(fixed[index])
            else:
                return None
        if self.engine.typed(resource, args):
            return (op, resource, tuple((0, v) for v in args))
        return None

    def writers(self, atom):
        """Yield each matching effect and the bindings forced by its output tuple."""
        op, resource, value = atom
        if op == 0:
            if (resource, value) in self.blocked_values or self.engine.slots[resource][1] == 1:
                return
            args = ()
        else:
            if self.engine.rels[resource][1] == 0:
                return
            args = tuple(v for _, v in value)
        # An absence can be established only by removing that exact fact.
        effect_op = WRITE_EFFECT[op]
        for rid, output in self.effects.get((effect_op, resource), ()):
            if op == 0 and output != value:
                continue
            domains = [self.engine.sort[s] for s in self.engine.rules[rid][0]]
            fixed = match_terms(() if op == 0 else output, args, domains)
            if fixed is None:
                continue
            blocked = self.excluded.get(rid, ())
            total = prod(len(domain) for i, domain in enumerate(domains) if i not in fixed)
            if total <= len(blocked):
                excluded = sum(all(binding[i] == v for i, v in fixed.items()) for binding in blocked)
                if excluded == total:
                    continue
            yield rid, fixed

    def unwritten(self, guard):
        atom = self.atom(guard, {})
        return atom is not None and next(self.writers(atom), None) is None

    def premises(self, rid, fixed):
        for guard in self.engine.rules[rid][1]:
            atom = self.atom(guard, fixed)
            if atom is not None:
                yield atom
