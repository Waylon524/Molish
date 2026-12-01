"""Unit-checked finite MolIR counter expressions."""

import re
from dataclasses import dataclass

COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")


def natural(text):
    if not re.fullmatch(r"[0-9]+", text) or int(text) >= 2**32:
        raise ValueError(f"expected an unsigned 32-bit integer, got {text!r}")
    return int(text)


def event_count_cap(comparison, threshold):
    if (type(comparison) is not int or comparison not in range(6)
            or type(threshold) is not int or not 0 <= threshold < 2**32):
        raise ValueError("TEMPORAL_COUNT: expected a comparison with an unsigned 32-bit threshold")
    cap = threshold + int(comparison in (0, 1, 3, 4))
    if cap >= 2**32:
        raise ValueError(f"TEMPORAL_COUNT_OVERFLOW: occurs {COMPARISONS[comparison]} needs a threshold below 4294967295")
    return cap


@dataclass(frozen=True)
class Counter:
    id: int
    owner: int
    unit: str
    maximum: int
    readonly: bool


def linear(text, counters, unit=None):
    constant, terms = 0, {}
    for part in text.split("+"):
        part = part.strip()
        if re.fullmatch(r"[0-9]+", part):
            constant += natural(part)
            continue
        match = re.fullmatch(r"(?:(\d+)\s*\*\s*)?([a-zA-Z_]\w*)", part)
        if not match or match[2] not in counters:
            raise ValueError(f"unknown counter or invalid count expression {part!r}")
        counter = counters[match[2]]
        coefficient = natural(match[1]) if match[1] else 1
        if coefficient == 0 or (unit is not None and unit != counter.unit):
            raise ValueError(f"invalid coefficient or incompatible units for {match[2]}")
        unit = counter.unit
        terms[counter.id] = terms.get(counter.id, 0) + coefficient
    if constant >= 2**32 or any(c >= 2**32 for c in terms.values()):
        raise ValueError("count expression exceeds wire range")
    return [unit, constant, [list(entry) for entry in sorted(terms.items())]]


def comparison(op, args, counters):
    left = linear(args[0], counters)
    right = linear(args[1], counters, left[0])
    left[0] = right[0]
    if left[0] is None:
        raise ValueError("comparison requires a counter with a unit")
    return [7, COMPARISONS.index(op), left, right]
