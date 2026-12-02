# -*- coding: utf-8 -*-
import unittest

from nr.deadlines import build_alerts, days_left, project_rows, resolve_as_of, window_state
from nr.export import load_dataset
from nr.schema import parse_dt, validate_dataset
from nr.verify import DATA_PATH


class TestDeadlines(unittest.TestCase):
    def setUp(self):
        self.data = load_dataset(DATA_PATH)
        self.as_of = self.data["as_of"]

    def test_window_state_boundaries(self):
        now = resolve_as_of("2026-12-02")
        self.assertEqual(window_state(parse_dt("2026-12-01 08:30"), parse_dt("2026-12-07 16:30"), now), "进行中")
        self.assertEqual(window_state(parse_dt("2026-12-10 08:30"), parse_dt("2026-12-20 16:30"), now), "未开始")
        self.assertEqual(window_state(parse_dt("2026-08-14 09:00"), parse_dt("2026-08-21 09:00"), now), "已截止")
        self.assertEqual(window_state(None, None, now), "无时间窗")

    def test_days_left(self):
        now = resolve_as_of("2026-12-02")
        self.assertEqual(days_left(parse_dt("2026-12-23 09:30"), now), 21)
        self.assertEqual(days_left(parse_dt("2026-12-07 16:30"), now), 5)

    def test_live_project_rows(self):
        rows = project_rows(self.data["notices"], self.as_of)
        c = next(r for r in rows if r["project"] == "一体化物业服务项目")
        gw = next(w for w in c["windows"] if w["name"] == "获取文件")
        dw = next(w for w in c["windows"] if w["name"] == "递交截止")
        self.assertEqual(gw["status"], "进行中")
        self.assertEqual(dw["days_left"], 21)
        corrected = next(r for r in rows if r["project"].startswith("演示项目-更正"))
        self.assertEqual(corrected["effective_deadline"], "2026-12-12 09:30")

    def test_countdown_uses_official_value_not_conflicting_aggregator(self):
        # W3 回归：冲突检测抓到错值后，倒计时也必须跟着用官方值
        rows = project_rows(self.data["notices"], self.as_of)
        a = next(r for r in rows if "施工单位采购" in r["project"])
        self.assertEqual(a["effective_deadline"], "2026-09-03 09:30")
        self.assertEqual(a["effective_source_id"], "SX273-A-02")
        ow = next(w for w in a["windows"] if w["name"] == "开标")
        self.assertEqual(ow["end"], "2026-09-03 09:30")

    def test_correction_also_moves_open_time(self):
        rows = project_rows(self.data["notices"], self.as_of)
        d = next(r for r in rows if r["project"].startswith("演示项目-更正"))
        ow = next(w for w in d["windows"] if w["name"] == "开标")
        self.assertEqual(ow["end"], "2026-12-12 09:30")

    def test_alerts_are_denoised(self):
        alerts = build_alerts(self.data["notices"], validate_dataset(self.data), self.as_of)
        self.assertLessEqual(len(alerts), 12)
        self.assertTrue(any(a["level"] == "P0" for a in alerts))
        self.assertLessEqual(len([a for a in alerts if a["type"] == "stale_unarchived"]), 1)
        self.assertTrue(all(a["evidence"] and a["action"] for a in alerts))


if __name__ == "__main__":
    unittest.main()
