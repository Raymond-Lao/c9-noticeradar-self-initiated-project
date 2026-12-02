# -*- coding: utf-8 -*-
import unittest

from nr.dedup import canonical, find_conflicts, group_by_project, project_key, reprint_groups
from nr.export import load_dataset
from nr.verify import DATA_PATH


def dataset():
    return load_dataset(DATA_PATH)


class TestDedup(unittest.TestCase):
    def test_same_project_different_phase_shares_key(self):
        a = {"unit": "U", "project": "铁路专用线维修项目", "lot": "1标段", "phase": "招标公告"}
        b = {"unit": "U", "project": "铁路专用线维修 项目", "lot": "1标段", "phase": "中标结果"}
        self.assertEqual(project_key(a), project_key(b))

    def test_similar_but_different_projects_do_not_merge(self):
        data = dataset()
        groups = group_by_project(data["notices"])
        keys = {g[0]["project"]: k for k, g in groups.items()}
        self.assertNotEqual(
            keys.get("铁路专用线维修项目和铁路专用线维修项目二期施工单位采购"),
            keys.get("铁路专用线维修项目和铁路专用线维修项目二期监理服务"),
        )

    def test_reprint_groups_found(self):
        groups = reprint_groups(dataset()["notices"])
        self.assertGreaterEqual(len(groups), 2)
        self.assertGreaterEqual(max(g["count"] for g in groups), 5)

    def test_conflict_uses_official_value(self):
        conflicts = find_conflicts(dataset()["notices"])
        self.assertGreaterEqual(len(conflicts), 1)
        c = [x for x in conflicts if x["field"] == "bid_deadline"][0]
        self.assertEqual(c["official_value"], "2026-09-03 09:30")
        self.assertEqual(c["other_value"], "2026-09-02 17:30")
        self.assertIn("official", c["resolution"])

    def test_canonical_prefers_official_over_newer_aggregator(self):
        older_official = {"id": "O", "source_tier": "official", "publish_date": "2026-09-03 20:35"}
        newer_agg = {"id": "A", "source_tier": "aggregator", "publish_date": "2026-09-03 23:59"}
        self.assertEqual(canonical([older_official, newer_agg])["id"], "O")


if __name__ == "__main__":
    unittest.main()
