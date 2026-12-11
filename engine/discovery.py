"""Bounded discovery of exact conservation laws, residues and structural dependencies.

Discovery is untrusted. Each exported statement must pass the same independent
verifier as an author declaration before it can be used by the solver.
"""

from collections import defaultdict
from fractions import Fraction
from math import gcd, lcm

from induction import induction_proof
from member_count import OP as COUNT_MEMBERS


class _Limit(Exception):
    pass


def _basis(matrix, columns, charge):
    """Rational nullspace via sparse Gaussian elimination, yielding primitive rows."""
    pivots = {}
    for raw in matrix:
        row = {i: Fraction(v) for i, v in raw.items() if v}
        while row:
            charge(len(row))
            key = min(row)
            factor = row[key]
            if key not in pivots:
                pivots[key] = {i: coeff / factor for i, coeff in row.items()}
                break
            charge(len(pivots[key]))
            for i, value in pivots[key].items():
                row[i] = row.get(i, 0) - factor * value
                if not row[i]:
                    del row[i]
                elif row[i].numerator.bit_length() + row[i].denominator.bit_length() > 4096:
                    raise _Limit
    for free in sorted(set(columns).difference(pivots)):
        vector = {free: Fraction(1)}
        for key in sorted(pivots, reverse=True):
            charge(len(pivots[key]))
            value = -sum(coef * vector.get(i, 0) for i, coef in pivots[key].items() if i != key)
            if value:
                vector[key] = value
        denominator = 1
        for value in vector.values():
            denominator = lcm(denominator, value.denominator)
            if denominator.bit_length() > 4096:
                raise _Limit
        ints = {i: int(x * denominator) for i, x in vector.items()}
        common = gcd(*ints.values())
        yield {i: x // common for i, x in ints.items()}


def _combos(basis, charge):
    """Emit representable generators, also cancelling opposite-signed components."""
    seen = set()
    for i, vector in enumerate(basis):
        candidates = [vector]
        if min(vector.values()) < 0:
            for other in basis[:i]:
                charge(len(vector) + len(other))
                for key in vector.keys() & other.keys():
                    if vector[key] * other[key] < 0:
                        charge(len(vector) + len(other))
                        combined = {k: abs(other[key]) * vector.get(k, 0) + abs(vector[key]) * other.get(k, 0)
                                    for k in vector.keys() | other.keys()}
                        candidates.append({k: v for k, v in combined.items() if v})
        for row in candidates:
            if not row or min(row.values()) < 0:
                continue
            common = gcd(*row.values())
            key = tuple(sorted((k, v // common) for k, v in row.items()))
            if key not in seen and max(v for _, v in key) < 2**32:
                seen.add(key)
                yield [list(pair) for pair in key]


def _conservation(engine, charge):
    columns = defaultdict(list)
    for counter, (unit, _, _) in engine.count.items():
        charge()
        columns[unit].append(counter)
    matrices = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for rid, (_, _, effects) in sorted(engine.rules.items()):
        for effect in effects:
            charge()
            if effect[0] != 3:
                continue
            _, key, sign, (unit, constant, terms) = effect
            factor = 1 if sign == 0 else -1
            # Distinct matrix columns for the constant and each variable
            # component of a rule's change prevent sampled rate collisions.
            matrix = matrices[unit]
            matrix[rid, None][key] += constant * factor
            for operand, weight in terms:
                charge()
                matrix[rid, operand][key] += weight * factor
    for unit, ids in sorted(columns.items()):
        basis = list(_basis(matrices[unit].values(), ids, charge))
        # Put non-negative vectors first so each mixed vector can use them.
        basis.sort(key=lambda row: min(row.values()) < 0)
        for terms in _combos(basis, charge):
            yield [unit, 0, terms]


def _dependencies(engine, charge):
    writers = defaultdict(set)
    for rid, (_, _, effects) in sorted(engine.rules.items()):
        for effect in effects:
            charge()
            op, key = effect[:2]
            resource = ("slot", key) if op == 0 else ("relation", key) if op in (1, 2) else ("counter", key)
            writers[resource].add(rid)
    for rid, (_, guards, effects) in sorted(engine.rules.items()):
        reads = set()
        for guard in guards:
            charge()
            op = guard[0]
            if op == 0:
                reads.add(("slot", guard[1]))
            elif op in (2, 3, 8):
                reads.add(("relation", guard[1]))
            elif op == COUNT_MEMBERS:
                charge(len(guard[2]))
                reads.update(("relation", atom[1]) for atom in guard[2])
            elif op == 7:
                for expr in guard[2:]:
                    charge(len(expr[2]))
                    reads.update(("counter", k) for k, _ in expr[2])
        for effect in effects:
            if effect[0] == 3:
                charge(len(effect[3][2]))
                reads.update(("counter", k) for k, _ in effect[3][2])
        for resource in sorted(reads):
            charge(1 + len(writers.get(resource, ())))
            yield {"reader": rid, "resource": list(resource), "potentialWriters": sorted(writers.get(resource, ()))}


def discover(engine, kinds, *, max_checks=100000):
    from arithmetic_v2 import _gcd

    kinds = {kinds} if isinstance(kinds, str) else set(kinds)
    unsupported = kinds.difference(("conservation", "invariants", "dependencies"))
    if unsupported:
        raise ValueError("unknown discovery category")
    if type(max_checks) is not int or max_checks <= 0:
        raise ValueError("expected a positive discovery budget")
    result = {"records": [], "properties": [], "dependencies": [], "complete": True, "checks": 0}

    def charge(n=1):
        if result["checks"] + n > max_checks:
            raise _Limit
        result["checks"] += n

    try:
        if kinds.intersection(("conservation", "invariants")):
            for expr in _conservation(engine, charge):
                charge(1 + len(engine.rules))
                record = ["discovered_mass_" + str(len(result["records"]) + 1), 0, expr]
                if induction_proof(engine, record) is not None:
                    result["records"].append(record)
        if "invariants" in kinds:
            for counter, (unit, _, _) in sorted(engine.count.items()):
                charge(1 + len(engine.rules))
                modulus = _gcd(engine, {counter: 1})
                if modulus == 0:
                    continue  # a constant is already a conservation candidate
                expr = [unit, 0, [[counter, 1]]]
                if 2 <= modulus < 2**32:
                    charge(len(engine.start))
                    residues = {engine.expr(expr, s) % modulus for s in engine.start}
                    if len(residues) == 1:
                        result["properties"].append([f"discovered_mod_{counter}", 1, expr, modulus, residues.pop()])
                for op, label in ((3, "nonincreasing"), (5, "nondecreasing")):
                    charge(1 + len(engine.rules))
                    record = [f"discovered_{label}_{counter}", op, expr]
                    if induction_proof(engine, record) is not None:
                        result["records"].append(record)
        if "dependencies" in kinds:
            result["dependencies"].extend(_dependencies(engine, charge))
    except _Limit:
        result.update(complete=False, stop="discovery limit")
    return result
