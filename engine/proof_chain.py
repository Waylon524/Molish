"""An ordered list of ground facts proved permanently false from one initial state."""

from finite import cbor


def blocked_roots(index, start, targets, checks_left):
    """Yield each provable root with its ordered prerequisites (possibly empty)."""
    # Bound optional discovery separately. If it yields no usable certificate, ordinary
    # search still has its original budget. Only distinct certified facts are charged.
    attempts = min(1024, checks_left)
    proved = {}
    path = set()

    def visit(atom):
        nonlocal attempts
        if attempts <= 0:
            return False
        attempts -= 1
        if atom in proved:
            return True
        if atom in path or len(path) >= 32 or index.engine.guards(start, [atom], ()):
            return False
        checkpoint = len(proved)
        path.add(atom)
        for rid, fixed in index.writers(atom):
            if not any(visit(p) for p in index.premises(rid, fixed)):
                while len(proved) > checkpoint:
                    proved.popitem()
                path.remove(atom)
                return False
        path.remove(atom)
        proved[atom] = None
        return True

    for position, root in targets:
        if attempts <= 0:
            break
        proved.clear()
        if visit(root):
            del proved[root]  # Callers reconstruct the root from the query.
            yield position, list(proved)


def find_chain(index, start, targets, checks_left, bytes_left):
    for position, lemmas in blocked_roots(index, start, targets, checks_left):
        proof = [position, *lemmas]
        if lemmas and len(cbor([start, 3, proof])) <= bytes_left:
            return proof
    return None


def check_chain(index, start, guards, proof):
    """Verify each fact from earlier facts, with no search or trust in a list of writers."""
    if not isinstance(proof, list) or len(proof) < 2:
        raise ValueError("CHAIN_FORMAT")
    position, *lemmas = proof
    if type(position) is not int or not 0 <= position < len(guards):
        raise ValueError("CHAIN_TARGET")
    return position, check_blocked(index, start, guards[position], lemmas)


def check_blocked(index, start, root, lemmas):
    known, used, steps = {}, set(), []
    for guard in [*lemmas, root]:
        atom = index.atom(guard, {})
        if atom is None or atom in known or index.engine.guards(start, [atom], ()):
            raise ValueError("CHAIN_CONDITION")
        reasons = []
        for rid, fixed in index.writers(atom):
            blockers = sorted({known[p] for p in index.premises(rid, fixed) if p in known})
            if not blockers:
                raise ValueError("CHAIN_UNCOVERED_WRITER")
            used.update(blockers)
            reasons.append((rid, fixed, blockers))
        known[atom] = len(steps)
        entry_banned = atom[0] == 0 and atom[1:] in index.blocked_values
        steps.append((atom, reasons, entry_banned))
    if used != set(range(len(lemmas))):
        raise ValueError("CHAIN_UNUSED_CONDITION")
    return steps
