# -*- coding: utf-8 -*-
"""NoticeRadar 项目生命周期时间线与生效截止日（纯标准库）。

一个项目不是「一条公告」，是「一串公告」：
招标计划 -> 招标公告 -> 更正公告 -> 中标候选人公示 -> 中标结果 / 成交结果。
倒计时必须取**更正后**的截止日，不能取原公告的。
"""
from __future__ import annotations

from collections import defaultdict

from .dedup import group_by_project, project_key
from .schema import PHASE_ORDER, parse_dt


def build_timelines(notices):
    groups = group_by_project(notices)
    out = {}
    for key, group in groups.items():
        items = sorted(
            group,
            key=lambda n: (
                PHASE_ORDER.get(n.get("phase"), 99),
                str(n.get("publish_date") or ""),
                n.get("id", ""),
            ),
        )
        out[key] = items
    return out


def effective_deadline(group):
    """取该项目当前生效的递交截止日 / 开标时间。

    两层规则：
    1) **同一阶段内先选官方基准**（source_tier=official 优先，其次发布时间新）——
       否则同一阶段 5 条转载里最后一条恰好是抄错时间的聚合站，倒计时就会用错值；
    2) **跨阶段取最后的非空值**——更正公告排在招标公告之后，因此能覆盖原公告。
       结果类公告通常没有截止日，不会误覆盖。

    W3 实跑时正是第 1 条没做，导致冲突检测报了错值、倒计时却仍采用错值。
    """
    stages = defaultdict(list)
    for n in group:
        stages[n.get("phase")].append(n)
    chosen = {}
    for phase, items in stages.items():
        official = [x for x in items if x.get("source_tier") == "official"]
        pool = official or items
        chosen[phase] = sorted(pool, key=lambda x: str(x.get("publish_date") or ""), reverse=True)[0]

    value, open_value, source_id = None, None, None
    for phase in sorted(chosen, key=lambda p: PHASE_ORDER.get(p, 99)):
        n = chosen[phase]
        if n.get("bid_deadline"):
            value = n["bid_deadline"]
            source_id = n["id"]
        if n.get("open_time"):
            open_value = n["open_time"]
    return {"bid_deadline": value, "open_time": open_value, "source_id": source_id}


def effective_map(notices):
    return {k: effective_deadline(v) for k, v in group_by_project(notices).items()}


def phase_anomalies(notices):
    """检测时间线里的结构性异常，返回可读的告警线索。"""
    timelines = build_timelines(notices)
    out = []
    for key, items in timelines.items():
        phases = [i.get("phase") for i in items]
        # 1) 阶段倒挂：按发布时间排序后，阶段序号出现回退
        by_date = sorted(items, key=lambda n: str(n.get("publish_date") or ""))
        seq = [PHASE_ORDER.get(p, 99) for p in (i.get("phase") for i in by_date)]
        if any(seq[i] > seq[i + 1] for i in range(len(seq) - 1)):
            out.append({
                "project_key": key,
                "project": items[0].get("project"),
                "type": "phase_inverted",
                "message": "公告阶段顺序与发布时间不一致（例如结果早于招标公告）",
                "evidence": " > ".join(str(i.get("phase")) for i in by_date),
            })
        # 2) 有结果类公告，但整个分组里没有招标公告
        has_result = any(p in ("中标候选人公示", "中标结果", "成交结果") for p in phases)
        has_tender = any(p in ("招标公告", "招标计划") for p in phases)
        if has_result and not has_tender:
            out.append({
                "project_key": key,
                "project": items[0].get("project"),
                "type": "missing_tender_stage",
                "message": "只收录到结果类公告，缺招标阶段；台账不完整但不应静默补全",
                "evidence": ", ".join(str(p) for p in phases),
            })
        # 3) 同一阶段出现多条 official（可能是真的多次公告，也可能是重复入库）
        stage_counts = defaultdict(int)
        for i in items:
            if i.get("source_tier") == "official":
                stage_counts[i.get("phase")] += 1
        for stage, c in stage_counts.items():
            if c > 1:
                out.append({
                    "project_key": key,
                    "project": items[0].get("project"),
                    "type": "duplicate_official",
                    "message": "同一阶段存在多条官方记录，需人工确认是否为重复入库",
                    "evidence": stage + " x" + str(c),
                })
    return out


def correction_overrides(notices):
    """列出所有「更正公告覆盖了旧截止日」的证据，供看板与 AAR 引用。"""
    out = []
    by_id = {n["id"]: n for n in notices}
    for n in notices:
        if n.get("phase") != "更正公告":
            continue
        parent = by_id.get(n.get("parent_id"))
        if not parent:
            continue
        out.append({
            "project_key": project_key(n),
            "project": n.get("project"),
            "old_deadline": parent.get("bid_deadline"),
            "new_deadline": n.get("bid_deadline"),
            "parent_id": parent["id"],
            "correction_id": n["id"],
        })
    return out
