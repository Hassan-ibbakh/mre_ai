import json
import os
import tempfile
import unittest

from agents.talent_ingestion import load_talents_from_source


class TalentIngestionTest(unittest.TestCase):
    def test_load_talents_from_json_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "talents.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump([
                    {
                        "title": "Amina Benali",
                        "sector": "agriculture",
                        "country": "Maroc",
                        "expertise_tags": "Agriculture,Data",
                        "years_experience": 8,
                        "description": "Expert en agro-tech",
                        "source_url": "https://example.com/amina",
                    }
                ], handle)

            talents = load_talents_from_source(path)
            self.assertEqual(len(talents), 1)
            self.assertEqual(talents[0]["title"], "Amina Benali")
            self.assertEqual(talents[0]["sector"], "agriculture")


if __name__ == "__main__":
    unittest.main()
