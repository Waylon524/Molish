"""The author name map is an inline, content-locked Molish 0.4 source."""

import base64

from finite03 import cbor
from molish04 import decode_cbor, dg, parse

PREFIX = "data:application/vnd.molish.symbols+cbor;base64,"
V1 = ("version", "groups", "slots", "fields", "rules")
SECTIONS = {1: V1, 2: (*V1, "relations"), 3: (*V1, "relations", "counters")}


def symbol_source(model_name, symbols):
    version = symbols["version"]
    data = cbor([symbols[key] for key in SECTIONS[version]])
    locator = PREFIX + base64.b64encode(data).decode("ascii")
    return [1, 3, "Molish author", model_name, str(version), locator, [1, dg(data)]]


def read_symbols(package):
    sources = [s for s in parse(package, 0)[3] if s[5].startswith(PREFIX)]
    if len(sources) != 1:
        raise ValueError("model must contain one author name map")
    source, = sources
    data = base64.b64decode(source[5][len(PREFIX):], validate=True)
    digest = dg(data)
    if source[6] != [1, digest]:
        raise ValueError("author name map digest mismatch")
    rows = decode_cbor(data)
    if not isinstance(rows, list) or not rows or type(rows[0]) is not int or rows[0] not in SECTIONS:
        raise ValueError("unsupported author name map version")
    sections = SECTIONS[rows[0]]
    if len(rows) != len(sections):
        raise ValueError("invalid author name map sections")
    return digest, dict(zip(sections, rows))
