import unittest
import tempfile
from pathlib import Path

from backend.memory import sinapse
from backend.memory.knowledge_governance import approved_rows
from backend.memory.knowledge_taxonomy import (
    CATEGORIES, LEGACY_AREAS, legacy_record_location, require_location,
)


class TaxonomyTests(unittest.TestCase):
    def test_approved_categories_and_entertainment(self):
        self.assertEqual(set(CATEGORIES), {
            "tecnologia", "ciencias", "matematica", "historia", "geografia",
            "saude", "entretenimento", "educacao", "economia_financas",
            "direito_sociedade", "artes_cultura", "engenharia", "cotidiano",
        })
        self.assertEqual(set(CATEGORIES["entretenimento"][1]), {
            "animes_mangas", "jogos_eletronicos", "filmes_series",
            "musica", "quadrinhos", "cultura_geek",
        })
        for category, (_, subs) in CATEGORIES.items():
            for sub in subs:
                self.assertEqual(require_location(category, sub), (category, sub))

    def test_rejects_unknown_invented_private_or_mismatched_destinations(self):
        for category, sub in (
            ("geek", "anime"), ("entretenimento", "anime_novo"),
            ("tecnologia", "fisica"), ("memoria_pessoal", "preferencias"),
            ("experiencias", "pessoal"), ("../tecnologia", "software"),
            ("Tecnologia", "Software"), ("tecnologia", "../software"),
            (None, "software"), ("tecnologia", []),
        ):
            with self.subTest(category=category, sub=sub), self.assertRaises(ValueError):
                require_location(category, sub)

    def test_catalog_is_immutable(self):
        with self.assertRaises(TypeError):
            CATEGORIES["new"] = ("New", {})
        with self.assertRaises(TypeError):
            CATEGORIES["tecnologia"][1]["new"] = "New"

    def test_every_bundled_record_has_authorized_location(self):
        self.assertEqual(set(sinapse.ROUTES), LEGACY_AREAS)
        self.assertEqual({p.stem for p in sinapse.PACKS.glob("*.json")}, LEGACY_AREAS)
        count = 0
        for pack in sinapse.PACKS.glob("*.json"):
            for key, note, source, reviewed, _, claim, value, _ in approved_rows(pack.read_bytes()):
                with self.subTest(pack=pack.stem, record=key):
                    path = legacy_record_location(pack.stem, key)
                    self.assertIsNotNone(path)
                    self.assertEqual(require_location(*path), path)
                    ref = sinapse.Reference(pack.stem, key, note, source, reviewed, claim, value)
                    self.assertEqual(ref.category_path, path)
                    count += 1
        self.assertGreater(count, 0)

    def test_legacy_maths_uses_specific_subcategories(self):
        self.assertEqual(legacy_record_location("matematica", "pitagoras"),
                         ("matematica", "geometria"))
        self.assertEqual(legacy_record_location("matematica", "media"),
                         ("matematica", "estatistica"))
        self.assertIsNone(legacy_record_location("matematica", "novo-assunto"))

    def test_unknown_pack_cannot_create_an_index_even_with_valid_bytes(self):
        raw = (sinapse.PACKS / "programacao.json").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for area in ("inventado", "entretenimento", "../programacao"):
                with self.subTest(area=area), self.assertRaises(ValueError):
                    sinapse._prepare(area, root, root / "indexes", raw=raw)
            self.assertEqual(list(root.iterdir()), [])
