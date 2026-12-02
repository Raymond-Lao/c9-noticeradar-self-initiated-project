# -*- coding: utf-8 -*-
"""NoticeRadar 时间窗、倒计时与预警规则（纯标准库）。

降噪是硬要求（C8 教训：『每个空格报一条』会让预警第一天就被关掉）：
- 已归档 / 已过期的历史项目不逐条报，只汇总成一条；
- 占位值、缺字段各合并成一条，不按字段刷屏；
- 每条预警必须带 evidence 与一个可执行 action。
"""
from __future__ import annotations

from datetime import datetime

from .dedup import canonical, canonical_records, find_conflicts, group_by_project
from .schema import is_placeholder, parse_dt
from .timeline import correction_overrides, effective_map, phase_anomalies

WINDOW_SPECS = (
    ("获取文件", "doc_get_start", "doc_get_end"),
    ("递交截止", None, "bid_deadline"),
    ("开标", None, "open_time"),
)


def resolve_as_of(value):
    dt = parse_dt(value)
    if dt is not None:
        return dt
    return datetime.strptime(str(value), "%Y-%m-%d")


def window_state(start, end, as_of):
    if end is None:
        return "无时间窗"
    if start is not None and as_of.date() < start.date():
        return "未开始"
    if as_of.date() <= end.date():
        return "进行中"
    return "已截止"


def days_left(end, as_of):
    if end is None:
        return None
    return (end.date() - as_of.date()).days


def project_rows(notices, as_of_value):
    """看板主表数据：每个项目一行，带三类时间窗的实时状态。"""
    as_of = resolve_as_of(as_of_value)
    eff = effective_map(notices)
    groups = group_by_project(notices)
    rows = []
    for main in canonical_records(notices):
        key = main["project_key"]
        group = groups[key]
        tender = [n for n in group if n.get("phase") == "招标公告" and n.get("source_tier") == "official"]
        base = canonical(tender) if tender else canonical(group)
        windows = []
        for name, skey, ekey in WINDOW_SPECS:
            start = parse_dt(base.get(skey)) if skey else None
            if name == "递交截止":
                end = parse_dt(eff[key]["bid_deadline"])
            elif name == "开标":
                # 更正公告也会改开标时间，必须和递交截止走同一套生效逻辑
                end = parse_dt(eff[key]["open_time"])
            else:
                end = parse_dt(base.get(ekey)) if ekey else None
            windows.append({
                "name": name,
                "start": start.strftime("%Y-%m-%d %H:%M") if start else "",
                "end": end.strftime("%Y-%m-%d %H:%M") if end else "",
                "status": window_state(start, end, as_of),
                "days_left": days_left(end, as_of),
            })
        rows.append({
            **main,
            "publish_date": base.get("publish_date"),
            "budget_raw": base.get("budget_raw"),
            "project_code": base.get("project_code"),
            "contact": base.get("contact"),
            "archived": bool(base.get("archived")),
            "data_origin": base.get("data_origin"),
            "windows": windows,
            "effective_deadline": eff[key]["bid_deadline"],
            "effective_source_id": eff[key]["source_id"],
        })
    return rows


def build_alerts(notices, validation, as_of_value):
    """生成预警列表。所有数值都从数据结构现算，不写死。"""
    as_of = resolve_as_of(as_of_value)
    conflicts = find_conflicts(notices)
    anomalies = phase_anomalies(notices)
    overrides = correction_overrides(notices)
    rows = project_rows(notices, as_of_value)
    by_id = {n["id"]: n for n in notices}
    alerts = []

    def add(level, kind, project, message, evidence, action):
        alerts.append({
            "id": "AL-%02d" % (len(alerts) + 1),
            "level": level,
            "type": kind,
            "project": project,
            "message": message,
            "evidence": evidence,
            "action": action,
        })

    # P0：来源冲突，官方优先
    for c in conflicts:
        add("P0", "source_conflict", c["project"],
            "同一阶段的关键字段在聚合站与官方原文不一致：%s" % c["field"],
            "官方 %s=%s (%s) / 聚合 %s=%s (%s)" % (
                c["official_id"], c["official_value"], c["official_source"],
                c["other_id"], c["other_value"], c["other_source"]),
            "台账采用官方值；在备注里保留聚合值作为线索，回查该站是否抄错")

    # P1：占位字段（合并，不按字段刷屏）
    ph = []
    for r in validation["results"]:
        n = by_id.get(r["id"], {})
        if "placeholder_budget" in r["warnings"] and n.get("data_origin") == "public_search":
            ph.append("%s 预算=%s" % (r["id"], n.get("budget_raw")))
    if ph:
        add("P1", "placeholder_value", "跨项目",
            "存在原文占位金额，不能当作真实预算参与统计",
            "; ".join(ph),
            "保留原文字符串并标记，导出时该字段输出为空，另附核验链接")

    # P1：缺关键时间字段 -> 人工复核（不猜日期）
    miss = []
    for r in validation["results"]:
        n = by_id.get(r["id"], {})
        if n.get("phase") == "招标公告" and ("missing_deadline" in r["warnings"] or "missing_doc_window" in r["warnings"]):
            miss.append(r["id"])
    if miss:
        add("P1", "needs_review", "跨项目",
            "有招标公告缺递交截止/获取文件窗口，系统拒绝自动补日期",
            "记录 ID: " + ", ".join(miss),
            "打开原文人工补齐；补齐前不生成倒计时、不写入 ICS")

    # 时间窗预警：只看未归档项目
    for row in rows:
        if row["archived"]:
            continue
        for w in row["windows"]:
            d = w["days_left"]
            if w["status"] != "进行中" or d is None or d < 0:
                continue
            if w["name"] == "获取文件" and d <= 7:
                add("P1", "doc_window_closing", row["project"],
                    "招标文件获取窗口剩 %d 天" % d,
                    "%s 至 %s (%s)" % (w["start"], w["end"], row["id"]),
                    "今天确认是否需要 CA 证书/注册，别等最后一天")
            elif w["name"] == "递交截止":
                if d <= 7:
                    level = "P0"
                elif d <= 14:
                    level = "P1"
                elif d <= 30:
                    level = "P2"
                else:
                    continue
                add(level, "deadline_soon", row["project"],
                    "距递交截止 %d 天" % d,
                    "生效截止 %s（来源 %s）" % (w["end"], row["effective_source_id"]),
                    "把该日期写入日历并倒排材料准备时间")

    # 更正公告覆盖：必须显式提示，否则用户会按旧日期准备
    for o in overrides:
        add("P2", "correction_applied", o["project"],
            "更正公告已覆盖原截止日，倒计时按新日期计算",
            "%s -> %s（%s 覆盖 %s）" % (
                o["old_deadline"], o["new_deadline"], o["correction_id"], o["parent_id"]),
            "在台账里保留旧值并标注被覆盖，注销旧日历事件")

    # 结构性异常
    for a in anomalies:
        add("P2", a["type"], a["project"], a["message"], a["evidence"],
            "回官方平台补齐缺失阶段；补不到就保留『不完整』标记，不要静默补全")

    # 已过期未归档：只汇总一条，不逐条刷屏
    stale = [r["project"] for r in rows
             if not r["archived"] and r["effective_deadline"]
             and days_left(parse_dt(r["effective_deadline"]), as_of) is not None
             and days_left(parse_dt(r["effective_deadline"]), as_of) < 0]
    if stale:
        add("P2", "stale_unarchived", "跨项目",
            "有 %d 个项目已过生效截止日但尚未归档" % len(stale),
            ", ".join(stale[:5]),
            "确认结果公告后批量归档，归档后不再进入预警")

    return alerts
