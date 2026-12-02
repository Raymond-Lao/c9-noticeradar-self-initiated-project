# -*- coding: utf-8 -*-
"""NoticeRadar 数据字典与校验（纯标准库）。

设计原则（来自 C8 的教训）：字段口径只在这里定义一次。
抽取器、去重器、导出器、看板、验收脚本全部引用 FIELDS，
避免同一字段在五个地方各写一遍正则，导致「文档数字漂移」。
"""
from __future__ import annotations

import re
from datetime import datetime

SCHEMA_VERSION = "1.0"

FIELDS = {
    "id": "记录唯一 ID",
    "unit": "采购/招标单位",
    "project": "项目名称（不含标段）",
    "lot": "标段（无则空串）",
    "phase": "公告阶段",
    "publish_date": "发布时间 YYYY-MM-DD[ HH:MM]",
    "source": "来源站点名称",
    "source_tier": "来源层级 official / aggregator",
    "source_url": "原文链接（合成数据为空）",
    "doc_get_start": "招标文件获取开始时间",
    "doc_get_end": "招标文件获取结束时间",
    "bid_deadline": "投标文件递交截止时间",
    "open_time": "开标时间",
    "budget_raw": "金额原文（保留单位与占位值，不做数值化）",
    "project_code": "招标/项目编号",
    "basis_no": "依据文号",
    "contact": "联系方式（必须已掩码）",
    "parent_id": "父公告 ID（更正/结果类挂回原公告）",
    "data_origin": "数据出处 public_search / synthetic",
    "verified_on": "核验日期",
    "synthetic_note": "合成数据声明（仅 synthetic 必填）",
    "archived": "是否已归档（用于预警降噪）",
    "notes": "备注与口径说明",
}

REQUIRED = (
    "id", "unit", "project", "phase", "publish_date",
    "source", "source_tier", "data_origin", "verified_on",
)

DATE_FIELDS = (
    "publish_date", "doc_get_start", "doc_get_end", "bid_deadline", "open_time",
)

PHASES = (
    "招标计划", "招标公告", "更正公告", "中标候选人公示", "中标结果", "成交结果",
)
PHASE_ORDER = {p: i for i, p in enumerate(PHASES)}

SOURCE_TIERS = ("official", "aggregator")
DATA_ORIGINS = ("public_search", "synthetic")

_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?$")
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
_EMAIL_RE = re.compile(r"([\w.\-]+)@([\w.\-]+\.\w+)")
# 允许官方常见的「0.000000 万元（人民币）」括号注解，否则占位值会漏网
_ZERO_MONEY_RE = re.compile(
    r"^[¥￥]?\s*0+(?:\.0+)?\s*(?:万元|元|万)?\s*(?:[（(][^)）]*[)）])?\s*$"
)

PLACEHOLDER_WORDS = ("", "-", "--", "null", "none", "n/a", "na", "待定", "未知", "暂无", "无", "tbd")


def parse_dt(value):
    """把 YYYY-MM-DD 或 YYYY-MM-DD HH:MM 解析成 datetime；失败返回 None。"""
    if value is None:
        return None
    s = str(value).strip()
    if not _DT_RE.match(s):
        return None
    fmt = "%Y-%m-%d %H:%M" if " " in s else "%Y-%m-%d"
    try:
        return datetime.strptime(s, fmt)
    except ValueError:
        return None


def fmt_dt(dt):
    """datetime -> 统一字符串；None -> None。"""
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%d %H:%M")


def is_placeholder(value):
    """识别空值、占位词与「0.000000 万元」这类原文占位金额。

    注意：这里刻意不把 0 当作一个正常数值 —— 公开公告里 0.000000 万元
    几乎总是「未填」，把它当真实金额会导致下游统计失真。
    """
    if value is None:
        return True
    s = str(value).strip().lower()
    if s in PLACEHOLDER_WORDS:
        return True
    if _ZERO_MONEY_RE.match(s):
        return True
    return False


def mask_pii(text):
    """手机号保留前 3 后 4，邮箱只保留域名。已掩码文本幂等。"""
    if not text:
        return ""
    s = str(text)
    s = _PHONE_RE.sub(lambda m: m.group(1)[:3] + "****" + m.group(1)[-4:], s)
    s = _EMAIL_RE.sub(lambda m: "***@" + m.group(2), s)
    return s


def has_raw_pii(text):
    """是否仍含未掩码的手机号或邮箱。用于验收的隐私检查。"""
    if not text:
        return False
    s = str(text)
    return bool(_PHONE_RE.search(s) or _EMAIL_RE.search(s))


def validate_notice(n):
    """返回 {errors, warnings, needs_review}。

    errors   = 数据不合法，验收必须 0
    warnings = 合法但需人工复核（占位、缺时间窗、来源待核）
    """
    errors, warnings = [], []

    for key in REQUIRED:
        if key not in n or is_placeholder(n[key]):
            errors.append("missing_required:" + key)

    if n.get("phase") not in PHASES:
        errors.append("bad_phase:" + str(n.get("phase")))
    if n.get("source_tier") not in SOURCE_TIERS:
        errors.append("bad_source_tier:" + str(n.get("source_tier")))
    if n.get("data_origin") not in DATA_ORIGINS:
        errors.append("bad_data_origin:" + str(n.get("data_origin")))

    for key in DATE_FIELDS:
        v = n.get(key)
        if v in (None, ""):
            continue
        if parse_dt(v) is None:
            errors.append("bad_datetime:" + key + "=" + str(v))

    start = parse_dt(n.get("doc_get_start"))
    end = parse_dt(n.get("doc_get_end"))
    if start and end and start > end:
        errors.append("doc_window_inverted")

    bid = parse_dt(n.get("bid_deadline"))
    opn = parse_dt(n.get("open_time"))
    if bid and opn and opn < bid:
        warnings.append("open_before_deadline")

    if n.get("data_origin") == "public_search":
        if not n.get("source_url"):
            errors.append("public_record_missing_url")
    if n.get("data_origin") == "synthetic":
        if not n.get("synthetic_note"):
            errors.append("synthetic_missing_note")
        if n.get("source_url"):
            errors.append("synthetic_has_url")

    # 区分「转载页没抄预算」和「原文写了个占位值」：
    # 前者是信息不全，后者是会被误当成真实金额的陷阱，不能混为一谈。
    if n.get("budget_raw") in (None, ""):
        warnings.append("missing_budget")
    elif is_placeholder(n.get("budget_raw")):
        warnings.append("placeholder_budget")

    if n.get("phase") == "招标公告" and not n.get("bid_deadline"):
        warnings.append("missing_deadline")

    if n.get("phase") == "招标公告" and not n.get("doc_get_start"):
        warnings.append("missing_doc_window")

    if has_raw_pii(n.get("contact")):
        errors.append("pii_leak:contact")

    if n.get("phase") == "更正公告" and not n.get("parent_id"):
        warnings.append("correction_without_parent")

    return {
        "errors": errors,
        "warnings": warnings,
        "needs_review": bool(errors or warnings),
    }


def validate_dataset(data):
    """校验整个数据集，返回逐条结果与汇总。"""
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("schema_version mismatch")
    results = []
    for n in data.get("notices", []):
        r = validate_notice(n)
        r["id"] = n.get("id")
        results.append(r)
    return {
        "results": results,
        "error_count": sum(len(r["errors"]) for r in results),
        "warning_count": sum(len(r["warnings"]) for r in results),
        "review_ids": [r["id"] for r in results if r["needs_review"]],
        "total": len(results),
    }
