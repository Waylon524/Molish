"""Name locks, model-independent questions and owner-indexed state updates."""

import unittest

from author_symbols import read_symbols
from finite03 import V
from molish import check_queries
from molish04 import get_case, pack, parse
from test_author_properties import EXAMPLES, compile_text


class AuthorBindingTests(unittest.TestCase):
    def test_relabelled_proofs_and_content_lock(self):
        source = """model Example
entities Proteins = A
state Form of A = precursor, processed
rule process when is(Form, precursor) -> set(Form, processed)
query end = is(Form, processed)"""
        reversed_names = source.replace("precursor", "temp").replace("processed", "precursor").replace("temp", "processed")
        model, package, engine = compile_text(source)
        other, changed, other_engine = compile_text(reversed_names)
        self.assertEqual(parse(package, 0)[0], parse(changed, 0)[0])
        digest, symbols = read_symbols(package)
        self.assertEqual(symbols["slots"], [[1, "Form", ["precursor", "processed"]]])
        self.assertEqual(symbols["rules"], [["process", [], [[1]]]])
        self.assertNotEqual(digest, read_symbols(changed)[0])
        self.assertNotEqual(package, changed)
        self.assertEqual(package, compile_text(source + "\n# presentation note")[1])
        fine = check_queries(model, package, engine)
        swapped = check_queries(other, changed, other_engine)
        a, b = (r["queries"]["end"] for r in (fine, swapped))
        self.assertNotEqual(a["queryCbor"], b["queryCbor"])
        self.assertNotEqual(a["resultCbor"], b["resultCbor"])
        self.assertEqual(a["frames"][-1]["states"]["Form"], "processed")
        self.assertEqual(b["frames"][-1]["states"]["Form"], "precursor")
        with self.assertRaisesRegex(ValueError, "QUERY_BINDING"):
            get_case(changed, bytes.fromhex(a["queryCbor"]), bytes.fromhex(a["resultCbor"]), bytes.fromhex(fine["caseId"]))
        with self.assertRaisesRegex(ValueError, "name map disagree"):
            check_queries(other, package, engine)
        body = parse(package, 0)
        body[3][0][5] = parse(changed, 0)[3][0][5]
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            read_symbols(pack(0, body))
        self.assertNotEqual(package, compile_text(source.replace("rule process ", "rule mature "))[1])

    def test_questions_do_not_declare_relations(self):
        base = """model Test
actors Protein = P
sites Pocket = S
state Form of P = raw, processed
rule process when is(Form, raw) -> set(Form, processed)
query endpoint = is(Form, processed)"""
        question = "\nquery occupied = bound(P, S)\ninvariant free = not (bound(P, S))\nexpect unreachable occupied"
        self.assertEqual(compile_text(base)[1], compile_text(base + question)[1])
        with self.assertRaisesRegex(ValueError, "occupied: undeclared occupancy"):
            check_queries(*compile_text(base + question))
        with self.assertRaisesRegex(ValueError, "free: undeclared occupancy"):
            check_queries(*compile_text(base + "\ninvariant free = not (bound(P, S))"))
        declared = "use occupancy\n" + base
        original = check_queries(*compile_text(declared))
        extra = check_queries(*compile_text(declared + question))
        for key in ("modelCbor", "modelDigest", "symbolsDigest"):
            self.assertEqual(original[key], extra[key])
        self.assertEqual(original["queries"]["endpoint"], extra["queries"]["endpoint"])
        self.assertEqual(extra["invariants"]["free"]["status"], "PASS")
        self.assertEqual(extra["expectations"]["occupied"]["status"], "PASS")

    def test_32_bindings(self):
        source = (EXAMPLES / "protein-processing-32.mol").read_text()
        model, package, engine = compile_text(source)
        (rid, (binders, guards, writes)), = engine.rules.items()
        rel, = model.fields["Form"].relations
        # Every write has exactly one argument, namely the actual rule binding.
        self.assertEqual((binders, guards, writes), ([3], [[3, rel, [V(0)]]], [[1, rel, [V(0)]]]))
        self.assertEqual(read_symbols(package)[1]["fields"], [["Form", 3, ["precursor", "processed"], [rel]]])
        initial, = engine.start
        ids = sorted(engine.sort[binders[0]])
        self.assertEqual(len(ids), 32)
        for i in ids:
            after, delta = engine.step(initial, rid, [i])
            self.assertEqual(after[1], ((rel, (i,)),))
            self.assertEqual(delta, [[1, rel, [i]]])
            for j in ids:
                step = engine.step(after, rid, [j])
                if i == j:
                    self.assertIsNone(step)
                else:
                    self.assertEqual(step[0][1], tuple(sorted(((rel, (i,)), (rel, (j,))))))
                    self.assertEqual(step[1], [[1, rel, [j]]])
        for order in (ids, reversed(ids)):
            state = initial
            for i in order:
                state, delta = engine.step(state, rid, [i])
                self.assertEqual(delta, [[1, rel, [i]]])
            self.assertEqual(len(state[1]), 32)
        report = check_queries(model, package, engine)
        row = report["queries"]["last_only"]
        self.assertEqual(row["events"][0]["binding"], ["P32"])
        self.assertEqual(len(row["events"]), 1)
        self.assertEqual(row["frames"][-1]["states"],
                         {f"Form(P{i})": "processed" if i == 32 else "precursor" for i in ids})
        self.assertEqual(report["expectations"]["blocked"]["status"], "PASS")
        self.assertFalse(report["diagnostics"])

    def test_initial_values_multistate_and_template(self):
        source = """model Example
entities Protein = A, B
state Form of Protein = raw, cut, folded
state Switch of A = off, on
initial is(Form, B, cut) & is(Switch, on)
template fold(x: entity) when is(Form, x, cut) -> set(Form, x, folded)
rule change(p: Protein) = fold(p) when is(Switch, on)
rule reset(p: Protein) when is(Form, p, folded) -> set(Form, p, raw)
query done = is(Form, B, folded)
query reset_B = is(Form, B, raw)"""
        model, package, engine = compile_text(source)
        report = check_queries(model, package, engine)
        done = report["queries"]["done"]
        self.assertEqual(done["frames"][0]["states"], {"Form(A)": "raw", "Form(B)": "cut", "Switch": "on"})
        self.assertEqual(done["events"][0]["binding"], ["B"])
        self.assertEqual(done["frames"][-1]["states"]["Form(B)"], "folded")
        self.assertEqual(report["queries"]["reset_B"]["frames"][-1]["states"]["Form(B)"], "raw")
        no_initial = source.replace("initial is(Form, B, cut) & is(Switch, on)", "")
        self.assertNotEqual(package, compile_text(no_initial)[1])
        self.assertEqual(read_symbols(package), read_symbols(compile_text(no_initial)[1]))
        self.assertEqual(check_queries(*compile_text(no_initial))["queries"]["done"]["verdict"], "NO")
        for extra, diagnostic in [
                ("initial is(Form, B, folded)", "conflicting initial"),
                ("initial is(Switch, off)", "conflicting initial"),
                ("initial is(Form, B, blue)", "unknown value"),
                ("entities Other = C\ninitial is(Form, C, raw)", "must belong to Protein"),
                ("entities Other = C\nrule wrong(p: Other) = fold(p)", "must belong to Protein")]:
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, diagnostic):
                compile_text(source + "\n" + extra)
        bad = compile_text(source + "\nrule mistake(p: Protein) when is(Switch, off) -> set(Switch, on)")
        self.assertIn("rule mistake: unused parameter p", bad[0].diagnostics)

    def test_fields_are_hidden_in_contact_projection(self):
        source = """model Example
use occupancy
actors Heads = A, B
sites Sites = S
state Form of Heads = raw, cut, folded
initial bound(A, S) & is(Form, A, cut)
rule fold(p: Heads) when is(Form, p, cut) -> set(Form, p, folded)
rule free = release(A, S) when is(Form, A, folded)
query goal = detached(A) & is(Form, B, raw)"""
        m, p, e = compile_text(source)
        q = check_queries(m, p, e, contact_views=["goal"])["queries"]["goal"]
        proj = q["projection"]
        self.assertEqual(proj["goal"], {"retained": ["detached(A)"], "omitted": ["is(Form, B, raw)"]})
        self.assertEqual(proj["fineEventIndices"], [1])
        self.assertEqual([x["states"] for x in proj["frames"]], [{}, {}])
        self.assertEqual(read_symbols(bytes.fromhex(proj["modelCbor"]))[1]["fields"], [])
