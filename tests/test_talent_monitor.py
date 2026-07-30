import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents.talent_monitor import extract_profile_from_entry


class TalentMonitorTests(unittest.TestCase):
    def test_extract_profile_from_entry_enriches_skills_and_experience(self):
        entry = {
            "title": "Youssef El Idrissi reçoit le prix d'innovation en immobilier",
            "description": "Youssef El Idrissi est un entrepreneur marocain spécialisé en immobilier, finance et investissement avec 10 ans d'expérience.",
            "url": "https://example.com/talent",
            "source": "Le Matin",
        }

        profile = extract_profile_from_entry(entry)

        self.assertEqual(profile["title"], "Youssef El Idrissi")
        self.assertIn("immobilier", profile["expertise_tags"])
        self.assertIn("finance", profile["expertise_tags"])
        self.assertEqual(profile["years_experience"], 10)
        self.assertEqual(profile["source_url"], "https://example.com/talent")
        self.assertEqual(profile["source_name"], "Le Matin")

    def test_extract_profile_from_entry_handles_missing_name(self):
        entry = {
            "title": "Un entrepreneur marocain récompensé pour son innovation agricole",
            "description": "Spécialiste en agriculture et agro-tech avec 8 ans d'expérience.",
            "url": "https://example.com/agri",
            "source": "Maroc Actu",
        }

        profile = extract_profile_from_entry(entry)

        self.assertEqual(profile["sector"], "agriculture")
        self.assertEqual(profile["years_experience"], 8)
        self.assertEqual(profile["country"], "Maroc")

    def test_extract_profile_from_entry_rejects_generic_news(self):
        entry = {
            "title": "Près de 98.000 hectares ravagés en France, un record historique",
            "description": "Une actualité générale sans profil de talent.",
            "url": "https://example.com/news",
            "source": "Challenge Maroc",
        }

        profile = extract_profile_from_entry(entry)

        self.assertIsNone(profile)

    def test_extract_profile_from_entry_rejects_person_without_profile_signal(self):
        entry = {
            "title": "Flavio Bolsonaro",
            "description": "Le sénateur brésilien est de passage au Maroc.",
            "url": "https://example.com/person",
            "source": "Maroc Diplomatique",
        }

        profile = extract_profile_from_entry(entry)

        self.assertIsNone(profile)


if __name__ == "__main__":
    unittest.main()
