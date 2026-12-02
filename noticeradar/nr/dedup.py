# -*- coding: utf-8 -*-
"""NoticeRadar 跨站去重、转载识别与来源冲突检测（纯标准库）。

真实痛点：同一份招标公告会被省平台、公共服务平台、若干商业站同时转载。
手工台账里它们会变成 5 条不同记录，人眼分不清「新项目」还是「同一条的转载」；
更危险的是聚合站可能把关键时间抄错。本模块解决这两件事。
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict

_PUNCT = re.compile(r"[\s\(\)（）\[\]【】、,，。.:：;；\-—_/\\]+")


def normalize(s):
    """项目名归一化：去空白与常见标点，全角括号统一，不改语义词。"""
    if s is None:
        return ""
    t = str(s).strip()
    t = t.replace("（", "(").replace("）", ")")
    t = _PUNCT.sub("", t)
    return t.lower()


def project_key(n):
    """项目指纹 = 单位 + 归一化项目名 + 归一化标段。

    刻意**不含阶段、来源、发布日期**：这些正是同一项目会变化的东西。
    也刻意不含 project_code：聚合站会把编号掩码成 E140****02693001，
    用它做键会把同一项目拆成两半。
    """
    raw = "|".join((normalize(n.get("unit")), normalize(n.get("project")), normalize(n.get("lot"))))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def group_by_project(notices):
    g = defaultdict(list)
    for n in notices:
        g[project_key(n)].append(n)
    return dict(g)


def reprint_groups(notices):
    """同项目 + 同阶段 + 多条不同来源 = 一组转载。"""
    buckets = defaultdict(list)
    for n in notices:
        buckets[(project_key(n), n.get("phase"))].append(n)
    out = []
    for (key, phase), items in buckets.items():
        urls = {i.get("source_url") for i in items if i.get("source_url")}
        if len(items) >= 2 and len(urls) >= 2:
            out.append({
                "project_key": key,
                "project": items[0].get("project"),
                "phase": phase,
                "count": len(items),
                "official": [i["id"] for i in items if i.get("source_tier") == "official"],
                "reprints": [i["id"] for i in items if i.get("source_tier") != "official"],
                "sources": [i.get("source") for i in items],
            })
    return sorted(out, key=lambda x: (-x["count"], x["project_key"]))


def canonical(group):
    """一组记录里的基准值：官方优先，其次发布时间新。

    注意：不能单纯按发布时间取最新 —— 候选人公示的转载页比官方页早 4 分钟，
    按时间排序会选中聚合站（SX273-A-08 20:31 vs 官方 20:35）。
    """
    official = [n for n in group if n.get("source_tier") == "official"]
    pool = official or list(group)
    return sorted(pool, key=lambda n: str(n.get("publish_date") or ""), reverse=True)[0]


CONFLICT_FIELDS = (
    "doc_get_start", "doc_get_end", "bid_deadline", "open_time", "project_code",
)


def _comparable(field, value):
    if value in (None, ""):
        return None
    s = str(value).strip()
    # 聚合站掩码过的编号不参与比对，否则会把「信息不完整」误报成「数据冲突」
    if field == "project_code" and "*" in s:
        return None
    return s


def find_conflicts(notices):
    """按 (项目, 阶段) 分组比较关键字段；以该阶段的 official 基准值为准找分歧。

    为什么不能按整个项目取一个基准：项目 A 的 official 记录里最新的是
    「中标结果」，它没有投标截止日。拿它当基准，招标公告阶段的错值就比不出来。
    """
    buckets = defaultdict(list)
    for n in notices:
        buckets[(project_key(n), n.get("phase"))].append(n)
    conflicts = []
    for (key, phase), group in buckets.items():
        base = canonical(group)
        for n in group:
            if n["id"] == base["id"]:
                continue
            for f in CONFLICT_FIELDS:
                b = _comparable(f, base.get(f))
                o = _comparable(f, n.get(f))
                if b and o and b != o:
                    conflicts.append({
                        "project_key": key,
                        "project": base.get("project"),
                        "phase": phase,
                        "field": f,
                        "official_value": b,
                        "official_id": base["id"],
                        "official_source": base.get("source"),
                        "other_value": o,
                        "other_id": n["id"],
                        "other_source": n.get("source"),
                        "resolution": "以 official 原文为准；聚合站值仅留作线索，不写入台账",
                    })
    return conflicts


def canonical_records(notices):
    """每个项目输出一条「主记录」（供看板主表使用）。

    主记录优先取招标公告（它才带完整时间窗），没有才退回阶段最新的一条。
    """
    out = []
    for key, group in group_by_project(notices).items():
        tender = [n for n in group if n.get("phase") == "招标公告" and n.get("source_tier") == "official"]
        base = canonical(tender) if tender else canonical(group)
        out.append({
            "project_key": key,
            "id": base["id"],
            "unit": base.get("unit"),
            "project": base.get("project"),
            "lot": base.get("lot"),
            "source": base.get("source"),
            "source_tier": base.get("source_tier"),
            "source_url": base.get("source_url"),
            "record_count": len(group),
            "phases": sorted({g.get("phase") for g in group if g.get("phase")}),
        })
    return sorted(out, key=lambda x: x["project_key"])
