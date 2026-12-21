import unittest

from backend.analysis.response_validation import normalize_citation_text
from backend.research.place_evidence import distances_supported, single_beach_reply


class PlaceEvidenceTests(unittest.TestCase):
    def test_distance_keeps_magnitude_and_unit(self):
        for excerpt in ("120 km/h", "120 quilômetros quadrados", "120 habitantes", "120 metros", "1200 km", "12,0 km", "em 120"):
            self.assertFalse(distances_supported("Fica a **120 km**.", [excerpt]))
        self.assertTrue(distances_supported("A 3 km.", ["A 3 quilômetros."]))
        self.assertFalse(distances_supported("3 km e 7 km", ["3 km", "7 praias"]))

    def setUp(self):
        self.question = "conhece alguma praia de la?"
        self.source = dict(citation_id="S02", citation_number=2,
                           snippet="Em Aracati, no Ceará, fica a praia de Canoa Quebrada.")
        self.meta = dict(provider="tavily", place_target=["aracati", "ce"], factual_place=True,
                         model_source_ids=["S02"], sources=[self.source])

    def test_verified_reply_uses_actual_source(self):
        for text in (self.source["snippet"], "A praia de Canoa Quebrada fica em Aracati.",
                     "Aracati abriga a Praia de Canoa Quebrada."):
            self.source["snippet"] = text
            self.assertEqual(single_beach_reply(self.question, self.meta),
                             "A Praia de Canoa Quebrada fica em Aracati. [[SRC:S02]]")

    def test_never_guess_or_use_hidden_material(self):
        for text in ("A praia de Canoa Quebrada não fica em Aracati.",
                     "A praia de Canoa Quebrada fica em Aracati?",
                     "Em Aracati, no Pará, fica a praia de Canoa Quebrada.",
                     "Aracati abriga a praia de", "A Praia de Iracema fica em Fortaleza."):
            self.source["model_evidence"] = text
            self.assertIsNone(single_beach_reply(self.question, self.meta))
        del self.source["model_evidence"]
        self.assertIsNone(single_beach_reply("Liste duas praias de lá", self.meta))
        self.source["shown_to_model"] = False
        self.assertIsNone(single_beach_reply(self.question, self.meta))
        self.source["shown_to_model"] = True
        self.meta["model_source_ids"] = []
        self.assertIsNone(single_beach_reply(self.question, self.meta))

    def test_conflicting_locations_trigger_abstention(self):
        answer = single_beach_reply(self.question, self.meta)
        self.assertEqual(normalize_citation_text(answer, {"S02": 2}),
                         ("A Praia de Canoa Quebrada fica em Aracati. [2]", 1, 0))
        self.meta["model_source_ids"].append("S01")
        self.meta["sources"].append(dict(citation_id="S01", citation_number=1,
                                         snippet="A praia de Canoa Quebrada fica em Fortaleza."))
        for _ in range(2):
            self.assertIn("fontes divergem", single_beach_reply(self.question, self.meta))
            self.meta["sources"].reverse()
