# -*- coding: utf-8 -*-
import unittest

from nr import schema


class TestSchema(unittest.TestCase):
    def test_parse_dt(self):
        self.assertIsNotNone(schema.parse_dt("2026-12-23 09:30"))
        self.assertIsNotNone(schema.parse_dt("2026-12-23"))
        self.assertIsNone(schema.parse_dt("2026/12/23"))
        self.assertIsNone(schema.parse_dt("待定"))

    def test_placeholder(self):
        for v in (None, "", "待定", "null", "0", "0.000000", "0.000000 万元", "￥0.00 元"):
            self.assertTrue(schema.is_placeholder(v), v)
        self.assertFalse(schema.is_placeholder("714.00(万元)"))
        self.assertFalse(schema.is_placeholder("6162896.00 元"))

    def test_mask_pii_is_idempotent(self):
        raw = "赵科长 15110622366 / 白靖 15535360866 / zzcxmglzb@163.com"
        once = schema.mask_pii(raw)
        self.assertIn("151****2366", once)
        self.assertIn("***@163.com", once)
        self.assertFalse(schema.has_raw_pii(once))
        self.assertEqual(schema.mask_pii(once), once)

    def test_validate_notice_flags_missing_deadline(self):
        n = {
            "id": "T-1", "unit": "U", "project": "P", "phase": "招标公告",
            "publish_date": "2026-12-01", "source": "S", "source_tier": "official",
            "data_origin": "synthetic", "verified_on": "2026-12-02",
            "synthetic_note": "自测", "budget_raw": "0.000000 万元",
            "bid_deadline": None, "contact": "",
        }
        r = schema.validate_notice(n)
        self.assertEqual(r["errors"], [])
        self.assertIn("placeholder_budget", r["warnings"])
        self.assertIn("missing_deadline", r["warnings"])
        self.assertTrue(r["needs_review"])

    def test_validate_notice_rejects_pii(self):
        n = {
            "id": "T-2", "unit": "U", "project": "P", "phase": "招标公告",
            "publish_date": "2026-12-01", "source": "S", "source_tier": "official",
            "data_origin": "public_search", "verified_on": "2026-12-02",
            "source_url": "https://example.org/a", "contact": "张三 13800138000",
            "bid_deadline": "2026-12-23 09:30", "doc_get_start": "2026-12-01 08:30",
        }
        r = schema.validate_notice(n)
        self.assertIn("pii_leak:contact", r["errors"])


if __name__ == "__main__":
    unittest.main()
