# -*- coding: utf-8 -*-
import csv
import json
import os
import tempfile
import unittest

from nr.export import build_payload, export_all, load_dataset
from nr.verify import DATA_PATH, RAW_DIR


class TestPipeline(unittest.TestCase):
    def test_end_to_end_and_idempotent(self):
        data = load_dataset(DATA_PATH)
        payload = build_payload(data, RAW_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            paths = export_all(payload, tmp)
            self.assertTrue(os.path.exists(paths["json"]))
            self.assertTrue(os.path.exists(paths["csv"]))
            self.assertTrue(os.path.exists(paths["ics"]))
            self.assertTrue(os.path.exists(paths["html"]))

            with open(paths["csv"], "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            self.assertEqual(len(rows), len(data["notices"]) + 1)
            self.assertEqual(len(rows[0]), 23)

            with open(paths["ics"], "r", encoding="utf-8", newline="") as f:
                ics = f.read()
            self.assertIn("BEGIN:VCALENDAR", ics)
            self.assertIn("END:VCALENDAR", ics)
            self.assertEqual(ics.count("BEGIN:VEVENT"), paths["ics_events"])

            with open(paths["html"], "r", encoding="utf-8") as f:
                page = f.read()
            self.assertIn('id="nr-data"', page)
            self.assertNotIn("<script src", page)
            self.assertNotIn("<link ", page)

            with open(paths["json"], "rb") as f:
                first = f.read()
            export_all(payload, tmp)
            with open(paths["json"], "rb") as f:
                second = f.read()
            self.assertEqual(first, second)

            with open(paths["json"], "r", encoding="utf-8") as f:
                back = json.load(f)
            self.assertEqual(back["counts"]["records"], 14)
            self.assertEqual(back["counts"]["projects"], 5)


if __name__ == "__main__":
    unittest.main()
