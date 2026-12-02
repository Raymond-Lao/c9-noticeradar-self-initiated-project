# -*- coding: utf-8 -*-
import unittest

from nr.export import load_dataset
from nr.timeline import build_timelines, correction_overrides, effective_map, phase_anomalies
from nr.verify import DATA_PATH


class TestTimeline(unittest.TestCase):
    def setUp(self):
        self.notices = load_dataset(DATA_PATH)["notices"]

    def test_four_stage_project_timeline(self):
        tl = build_timelines(self.notices)
        found = None
        for items in tl.values():
            phases = [i["phase"] for i in items]
            if "招标计划" in phases and "中标结果" in phases:
                found = phases
        self.assertIsNotNone(found)
        self.assertEqual(found.index("招标计划") < found.index("招标公告"), True)
        self.assertEqual(found.index("招标公告") < found.index("中标结果"), True)

    def test_correction_overrides_old_deadline(self):
        eff = effective_map(self.notices)
        key = next(k for k, v in eff.items() if v["bid_deadline"] == "2026-12-12 09:30")
        self.assertEqual(eff[key]["source_id"], "SYN-D-01")
        ov = correction_overrides(self.notices)
        self.assertEqual(len(ov), 1)
        self.assertEqual(ov[0]["old_deadline"], "2026-12-05 09:30")

    def test_anomaly_is_reported_not_silently_fixed(self):
        anomalies = phase_anomalies(self.notices)
        self.assertFalse(any(a["type"] == "phase_inverted" for a in anomalies))
        self.assertTrue(any(a["type"] == "missing_tender_stage" for a in anomalies))


if __name__ == "__main__":
    unittest.main()
