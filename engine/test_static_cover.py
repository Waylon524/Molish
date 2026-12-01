"""Check static cover proofs against concrete trajectories and mutations of the premises."""

import unittest

from author_verify import verify_certificate
from capacity_bound import capacity_checks, find_capacity_bound
from finite import cbor
from molir import dg, pack, pack_state_query, parse
from solver import bounded
from test_author_properties import compile_text
from test_capacity_bound import claimed_no


def allocation(reverse=False, resource_key_only=False, extra=""):
    def fits(client, token):
        return f"fits({token}, {client})" if reverse else f"fits({client}, {token})"

    facts = [fits(c, t) for c in "ABCDE" for t in "XY"] + [fits("A", t) for t in "ZW"]
    return "\n".join([
        "model Allocation", "entities Client = A, B, C, D, E", "entities Token = X, Y, Z, W",
        "state Use of Client = idle, active", "static " + fits("Client", "Token"),
        "fact " + " & ".join(facts),
        "dynamic lease(Client, Token)" + ("" if resource_key_only else " key(1)") + " key(2)",
        "rule take(c: Client, t: Token) when " + fits("c", "t") +
        " & none lease(_, t) -> add lease(c, t) & set(Use, c, active)",
        "rule give(c: Client, t: Token) when lease(c, t) -> remove lease(c, t) & set(Use, c, idle)",
        extra, "query four = count(c: Client where is(Use, c, active)) >= 4", "",
    ])


def inputs(source, limits=(1, 1024, 100000, 65536)):
    model, package, engine = compile_text(source)
    target, _ = model.queries["four"]
    query = pack_state_query(dg(package), 0, target, [], list(limits))
    return model, package, engine, target, query


def proof_for(engine, target):
    return find_capacity_bound(engine, engine.start[0], [(0, target[1][0], 4)], 100000, 65536)


class StaticCoverTests(unittest.TestCase):
    def test_mixed_cover_and_reversed_table_without_member_key(self):
        for reverse, single_key in ((False, False), (True, True)):
            with self.subTest(reverse=reverse):
                model, package, engine, target, query = inputs(allocation(reverse, single_key))
                proof = proof_for(engine, target)
                self.assertEqual(proof, [0, 0, model.relations["lease"][0], 0, model.relations["fits"][0],
                                         int(reverse), [model.entities["A"][0]],
                                         [model.entities[t][0] for t in "XY"]])
                result = claimed_no(package, query, engine.start[0], proof)
                self.assertEqual(verify_certificate(package, query, result)[1], "NO")
                self.assertEqual(bounded(engine, 0, target, parse(query, 1)[4], compact=False)[0], 1)

    def test_changed_edge_guard_and_initial_make_four_possible(self):
        source = allocation()
        _, _, original, target, _ = inputs(source)
        proof = proof_for(original, target)
        variants = [
            (source.replace("fact fits(A, X)", "fact fits(B, W) & fits(A, X)"), "UNCOVERED_EDGE"),
            (allocation(extra="initial lease(B, W) & is(Use, B, active)"), "INCLUSION"),
            (allocation(extra="rule bypass(c: Client, d: Client, t: Token) when fits(d, t) & none lease(_, t)"
                              " -> add lease(c, t) & set(Use, c, active)"), "INCLUSION"),
            (source.replace(" & set(Use, c, idle)", ""), "RULE"),
        ]
        for text, error in variants:
            with self.subTest(error=error):
                _, package, engine, target, query = inputs(text, (1, 10000, 1000000, 65536))
                forged = claimed_no(package, query, engine.start[0], proof)
                with self.assertRaisesRegex(ValueError, error):
                    verify_certificate(package, query, forged)
                decision = bounded(engine, 0, target, parse(query, 1)[4], compact=False)
                self.assertEqual(decision[0], 0)
                witness = pack(2, [dg(package), dg(query), *decision])
                self.assertEqual(verify_certificate(package, query, witness)[1], "YES")

    def test_ground_insertion_requires_its_actual_tuple(self):
        for token, client, expected in (("W", "A", True), ("W", "B", False)):
            text = allocation(reverse=True, extra=(
                f"rule fixed when none lease(_, {token}) -> add lease({client}, {token}) & set(Use, {client}, active)"))
            _, _, engine, target, _ = inputs(text)
            self.assertEqual(proof_for(engine, target) is not None, expected)

    def test_cover_membership_and_both_case_and_shared_budgets(self):
        model, package, engine, target, query = inputs(allocation())
        start, = engine.start
        proof = proof_for(engine, target)
        left, right = proof[6:]
        for tail in (([], right), (left, right[:1]), (left, right[::-1]), (left, left),
                     (left * 2, right), (["A"], right)):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                verify_certificate(package, query, claimed_no(package, query, start, [*proof[:6], *tail]))
        for bad in ([*proof[:4], model.relations["lease"][0], *proof[5:]],
                    [*proof[:5], 1, *proof[6:]], [*proof[:4], [], *proof[5:]]):
            with self.assertRaises(ValueError):
                verify_certificate(package, query, claimed_no(package, query, start, bad))
        cost = capacity_checks(engine, proof)
        self.assertEqual(cost, 2 + 2 + 1 + 2 + 12 + 3)
        size = len(cbor([start, 8, proof]))
        for checks, nbytes, expected in ((cost, size, "NO"), (cost-1, size, "UNKNOWN"),
                                        (cost, size-1, "UNKNOWN")):
            limits = [1, 1, checks, nbytes]
            query = pack_state_query(dg(package), 0, target, [], limits)
            decision = bounded(engine, 0, target, limits, compact=True)
            outcome = verify_certificate(package, query, pack(2, [dg(package), dg(query), *decision]))[1]
            self.assertEqual(outcome, expected)
            if expected == "UNKNOWN":
                with self.assertRaises(ValueError):
                    verify_certificate(package, query, claimed_no(package, query, start, proof))
        extra = "initial case default\ninitial case lease(A, Z) & is(Use, A, active)"
        _, package, engine, target, _ = inputs(allocation(extra=extra))
        query = pack_state_query(dg(package), 0, target, [], [2, 2, 2*cost-1, 2048])
        forged = pack(2, [dg(package), dg(query), 1, 1, 0, [[s, 8, proof] for s in engine.start]])
        with self.assertRaisesRegex(ValueError, "shared check budget"):
            verify_certificate(package, query, forged)
