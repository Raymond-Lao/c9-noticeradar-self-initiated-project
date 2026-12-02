# -*- coding: utf-8 -*-
import os
import unittest

from nr.extract import extract_file, extract_from_text
from nr.verify import RAW_DIR


def sample(name):
    return extract_file(os.path.join(RAW_DIR, name))


class TestExtract(unittest.TestCase):
    def test_sx273_tender(self):
        r = sample("01_sx273_tender.txt")
        f = r["fields"]
        self.assertEqual(f["doc_get_start"], "2026-08-14 09:00")
        self.assertEqual(f["doc_get_end"], "2026-08-21 09:00")
        self.assertEqual(f["bid_deadline"], "2026-09-03 09:30")
        self.assertEqual(f["open_time"], "2026-09-03 09:30")
        self.assertEqual(f["project_code"], "E1400000911002693001")
        self.assertIn("晋粮储办规", f["basis_no"] or "")
        self.assertIn("151****2366", f["contact"] or "")

    def test_ccgp337_property(self):
        r = sample("02_ccgp337_property.txt")
        f = r["fields"]
        self.assertEqual(f["doc_get_start"], "2026-12-01 08:30")
        self.assertEqual(f["doc_get_end"], "2026-12-07 16:30")
        self.assertEqual(f["bid_deadline"], "2026-12-23 09:30")
        self.assertEqual(f["open_time"], "2026-12-23 09:30")
        self.assertEqual(f["project_code"], "HBCZ-2603011934-264980")
        self.assertIn("156****1716", f["contact"] or "")

    def test_award_has_no_deadline_and_marks_review(self):
        r = sample("03_sx273_award.txt")
        self.assertIsNone(r["fields"]["bid_deadline"])
        self.assertIn("bid_deadline", r["needs_review"])
        self.assertIn("6162896.00", r["fields"]["budget_raw"] or "")

    def test_never_invents_a_date(self):
        r = extract_from_text("本项目暂无时间安排，具体另行通知。")
        self.assertIsNone(r["fields"]["bid_deadline"])
        self.assertEqual(r["hit_count"], 0)
        self.assertEqual(len(r["needs_review"]), r["total"])

    def test_signal_table_matches_fields(self):
        from nr.extract import SIGNAL_TABLE, EXTRACT_FIELDS
        self.assertEqual(len(SIGNAL_TABLE), 7)
        self.assertEqual(len(EXTRACT_FIELDS), 8)
        self.assertTrue(all(s.get("counter_example") for s in SIGNAL_TABLE))


if __name__ == "__main__":
    unittest.main()
