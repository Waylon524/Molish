"""Lower author citations to ordinary Molish evidence, source and claim records."""

import re
import shlex

ORIGINS = ("literature", "database", "ai", "human")
KINDS = ("assumption", "observation", "literature")
STANCES = ("supports", "opposes", "mentions")


def source_record(sid, text):
    fields = shlex.split(text, comments=True)
    if len(fields) not in (5, 7) or fields[0] not in ORIGINS:
        raise ValueError('expected origin "issuer" "record" "version" "locator" [sha256 DIGEST]')
    origin, issuer, record, version, locator = fields[:5]
    lock = [0]
    if len(fields) == 7:
        if fields[5] != "sha256" or not re.fullmatch(r"[0-9a-fA-F]{64}", fields[6]):
            raise ValueError("expected a SHA-256 hex digest")
        lock = [1, bytes.fromhex(fields[6])]
    if not all((issuer, record, version, locator)) or locator.startswith("data:application/vnd.molish.symbols+"):
        raise ValueError("invalid source metadata")
    return [sid, ORIGINS.index(origin), issuer, record, version, locator, lock]


def lower_evidence(model, core, claims):
    kinds = {}
    rules = {row[1]: row for row in core[8]}
    for source, kind, stance, target in model.citations:
        key = (source, kind)
        if key not in kinds:
            eid = len(core[0][3]) + 1
            kinds[key] = eid
            core[0][3].append([eid, KINDS.index(kind), source, "", []])
        eid = kinds[key]
        if target[0] == "rule":
            targets = [[1, rid] for rid, (name, _) in model.compiled_rules.items() if name == target[1]]
            if not targets:
                raise ValueError(f"claim rule {target[1]} has no compiled instances")
        else:
            targets = [target]
        for item in targets:
            claims.append([len(claims) + 1, model.sources[source][0], eid, item, STANCES.index(stance)])
            if item[0] == 1 and stance == "supports" and eid not in rules[item[1]][5]:
                rules[item[1]][5].append(eid)
    for rule in rules.values():
        rule[5].sort()
