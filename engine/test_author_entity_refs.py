"""Cross-study concepts do not merge entities, assay data, or species."""
from copy import deepcopy
from pathlib import Path
import unittest

from author import AuthorModel, compile_file
from author_entity_refs import compare_entity_refs, load_entity_refs, validated_refs
from molish import check_queries
from molish04 import dg

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "author"


class EntityReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.package, engine = compile_file(EXAMPLES / "subunit-readout.mol")
        base = check_queries(cls.model, cls.package, engine)
        cls.human, cls.bovine = [
            dict(base, entityRefs=load_entity_refs(EXAMPLES / f"subunit-{species}.refs.json", cls.model, cls.package))
            for species in ("human", "bovine")]

    def test_species_and_instances(self):
        result = compare_entity_refs(self.human, self.bovine)
        self.assertEqual(result["sameConcept"], [])
        pairs = result["declaredHomology"]
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["left"]["instances"], ["Beta1", "Beta2"])
        self.assertEqual(pairs[0]["right"]["taxon"], "NCBITaxon:9913")
        self.assertEqual(result["right"]["unmapped"], ["Head"])
        result = compare_entity_refs(self.human, self.human)
        self.assertEqual(len(result["sameConcept"]), 1)
        self.assertEqual(result["sameConcept"][0]["right"]["instances"], ["Beta1", "Beta2"])
        self.assertNotEqual(self.human["entityRefs"]["refsDigest"], self.bovine["entityRefs"]["refsDigest"])
        self.assertEqual(self.human["modelCbor"], self.bovine["modelCbor"])

    def test_different_models_and_names(self):
        model = AuthorModel()
        model.read("model SingleSubunit\nentities Protein = Copy\nstate Form of Copy = basal, labeled\n"
                   "query labeled = is(Form, labeled)\n", "study2")
        package, engine = model.package()
        report = check_queries(model, package, engine)
        def compare(taxon, kind):
            doc = {"model": model.name, "modelDigest": dg(package).hex(), "version": 1,
                   "entities": {"Copy": {"taxon": taxon, "kind": kind, "id": "UniProtKB:P06576"}}}
            report["entityRefs"] = validated_refs(doc, model.name, dg(package).hex(), model.entities)
            return compare_entity_refs(self.human, report)
        same = compare("NCBITaxon:9606", "protein")["sameConcept"][0]
        self.assertEqual(same["right"]["instances"], ["Copy"])
        self.assertEqual(same["left"]["instances"], ["Beta1", "Beta2"])
        for context in [(None, "protein"), ("NCBITaxon:9913", "protein"), ("NCBITaxon:9606", "gene")]:
            ambiguous = compare(*context)
            self.assertFalse(ambiguous["sameConcept"])
            self.assertEqual(len(ambiguous["unresolvedContext"]), 1)

    def test_malformed_stale_and_edited_reports(self):
        for change in ("modelDigest", "refsDigest", "id", "unknown", "self", "wrong-kind"):
            right = deepcopy(self.bovine)
            note = right["entityRefs"]
            row = note["entities"]["Beta1"]
            if change in ("modelDigest", "refsDigest"):
                note[change] = "0" * 64
            elif change == "unknown":
                note["entities"]["NewSubunit"] = row
            elif change == "id":
                row["id"] = "P00829"
            elif change == "self":
                row["homologousTo"] = [row["id"]]
            else:
                row["kind"] = "rna"
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare_entity_refs(self.human, right)
