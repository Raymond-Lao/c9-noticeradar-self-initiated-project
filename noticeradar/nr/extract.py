# -*- coding: utf-8 -*-
"""NoticeRadar 正文 -> 结构化字段的规则抽取器（纯标准库）。

关键设计：**先有信号表，再有代码**（C8 R5/v3 的经验）。
SIGNAL_TABLE 把「哪类文字算哪个字段、什么情况下会误判」写死在这里，
正则只是它的实现。这样每次改规则都能对照信号表评估，不会过拟合到单个例子。

明确边界：这是**规则抽取**，不是语义理解。任何没命中的字段都会被标记
needs_review，绝不猜一个日期填进去 —— 公告时间窗填错的代价远高于留空。
"""
from __future__ import annotations

import re
from datetime import datetime

from .schema import mask_pii, is_placeholder

EXTRACT_FIELDS = (
    "doc_get_start", "doc_get_end", "bid_deadline", "open_time",
    "budget_raw", "project_code", "basis_no", "contact",
)

# 信号表：字段 / 判定信号 / 置信度 / 已知反例（写进文档与拿来说明）
SIGNAL_TABLE = (
    {
        "field": "doc_get_start / doc_get_end",
        "signal": "『获取时间: A -- B』或『获取招标文件时间 A 至 B』，B 后常跟『每日上午 x:xx … 下午 … 至 x:xx』",
        "confidence": 0.90,
        "counter_example": "『获取方法:登录平台下载』不含日期，不能当时间窗；『标书发售时间』是同一字段的别名。",
    },
    {
        "field": "bid_deadline",
        "signal": "『递交截止时间 / 提交投标文件截止时间 / 投标文件递交截止时间』后紧跟的日期时间",
        "confidence": 0.90,
        "counter_example": "『投标文件递交截止时间后将无法上传』是说明句，不含新日期，须靠标签+紧邻位置限定。",
    },
    {
        "field": "open_time",
        "signal": "『开标时间』后紧跟的日期时间；通常与 bid_deadline 相同",
        "confidence": 0.85,
        "counter_example": "『开标地点』『开标方式:网上开标』不是时间。",
    },
    {
        "field": "budget_raw",
        "signal": "『项目总投资 / 预算金额 / 中标价格』后的数值串，保留单位与括号写法",
        "confidence": 0.80,
        "counter_example": "『售价:￥300.0 元』是标书售价，不是项目预算；『0.000000 万元』是占位值，必须标记而非当金额。",
    },
    {
        "field": "project_code",
        "signal": "『招标编号 / 项目编号 / 采购编号』后的字母数字串，允许 * 掩码",
        "confidence": 0.85,
        "counter_example": "聚合站常把编号写成 E140****02693001，掩码值不得覆盖官方完整编号。",
    },
    {
        "field": "basis_no",
        "signal": "『依据文号』后的文号串，含中文与方括号",
        "confidence": 0.85,
        "counter_example": "『依据文件:…办公室文件』是文件名，不是文号。",
    },
    {
        "field": "contact",
        "signal": "全文中的 1[3-9]xxxxxxxxx 手机号与邮箱，抽取后立即掩码",
        "confidence": 0.95,
        "counter_example": "监督部门电话 0354-5750273 是座机，不匹配手机号规则；证书编号里的长数字也不应误判。",
    },
)

_DT_NAMED = re.compile(
    r"(?P<y>\d{4})\s*[-年]\s*(?P<mo>\d{1,2})\s*[-月]\s*(?P<d>\d{1,2})\s*日?"
    r"(?:\s*(?P<h>\d{1,2})\s*[:点时]\s*(?P<mi>\d{1,2})\s*分?(?:\s*:\s*(?P<ss>\d{1,2}))?)?"
)
_DT_BODY = (
    r"\d{4}\s*[-年]\s*\d{1,2}\s*[-月]\s*\d{1,2}\s*日?"
    r"(?:\s*\d{1,2}\s*[:点时]\s*\d{1,2}\s*分?(?:\s*:\s*\d{1,2})?)?"
)
_DATE_ONLY = r"\d{4}\s*[-年]\s*\d{1,2}\s*[-月]\s*\d{1,2}\s*日?"

_GET_A = re.compile(
    r"获取时间\s*[:：]\s*(" + _DT_BODY + r")\s*(?:--|—|至|到|~)\s*(" + _DT_BODY + r")"
)
_GET_B = re.compile(
    r"(?:获取招标文件时间|获取采购文件时间|招标文件获取时间|标书发售时间)"
    r"\s*[:：]?\s*(" + _DATE_ONLY + r")\s*(?:至|到|--|—)\s*(" + _DATE_ONLY + r")"
)
_GET_C = re.compile(
    r"时间\s*[:：]\s*(" + _DATE_ONLY + r")\s*(?:至|到)\s*(" + _DATE_ONLY + r")"
    r"(?=[^\n]{0,80}(?:上午|每天上午))"
)

_BID = re.compile(
    r"(?:递交截止时间|提交投标文件截止时间|投标文件递交截止时间|投标截止时间|响应文件递交截止时间|递交截止)"
    r"\s*[:：]\s*(" + _DT_BODY + r")"
)
_OPEN = re.compile(r"开标时间\s*[:：]?\s*(" + _DT_BODY + r")")
_BUDGET = re.compile(
    r"(?:项目总投资|预算金额|中标价格|中标价|最高限价)\s*[:：]\s*([^\s,，。;；\n]{1,30})"
)
_CODE = re.compile(
    r"(?:招标编号|项目编号|采购编号|招标项目编号|采购项目编号)\s*[:：]\s*([A-Za-z0-9*\-_]{4,40})"
)
_BASIS = re.compile(r"依据文号\s*[:：]\s*([^\s,，。;；\n]{2,40})")
_PHONE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
_EMAIL = re.compile(r"([\w.\-]+)@([\w.\-]+\.\w+)")
_AM = re.compile(r"上午\s*[:：]?\s*(\d{1,2})\s*[:：]\s*(\d{2})")
_PM_END = re.compile(r"下午\s*[:：]?\s*\d{1,2}\s*[:：]\s*\d{2}\s*(?:至|到|-)\s*(\d{1,2})\s*[:：]\s*(\d{2})")


def _parse_one(s):
    """把一段日期文字解析成 (datetime, 是否自带时分)。"""
    m = _DT_NAMED.search(s or "")
    if not m:
        return None, False
    try:
        dt = datetime(
            int(m.group("y")), int(m.group("mo")), int(m.group("d")),
            int(m.group("h")) if m.group("h") else 0,
            int(m.group("mi")) if m.group("mi") else 0,
        )
    except ValueError:
        return None, False
    return dt, bool(m.group("h"))


def _fmt(dt):
    return None if dt is None else dt.strftime("%Y-%m-%d %H:%M")


def _extract_get_window(text):
    """返回 (start, end, evidence, confidence)。"""
    m = _GET_A.search(text)
    if m:
        a, _ = _parse_one(m.group(1))
        b, _ = _parse_one(m.group(2))
        return a, b, m.group(0)[:160], 0.90

    m = _GET_B.search(text) or _GET_C.search(text)
    if m:
        a, _ = _parse_one(m.group(1))
        b, _ = _parse_one(m.group(2))
        tail = text[m.end(): m.end() + 180]
        am = _AM.search(tail)
        pm = _PM_END.search(tail)
        conf = 0.75
        if am and a:
            a = a.replace(hour=int(am.group(1)), minute=int(am.group(2)))
            conf = 0.90
        if pm and b:
            b = b.replace(hour=int(pm.group(1)), minute=int(pm.group(2)))
            conf = 0.90
        elif b:
            b = b.replace(hour=23, minute=59)
        return a, b, m.group(0)[:160] + " | 补时:" + (tail[:60] if am or pm else "未命中"), conf

    return None, None, "", 0.0


def extract_from_text(text):
    """从公告正文抽取 8 个核心字段。

    返回 {fields, confidence, evidence, needs_review, hit_count, total}。
    needs_review 是「没抽到 / 抽到占位值」的字段列表，供人工复核，
    也是验收脚本检查「不猜数据」的依据。
    """
    text = text or ""
    fields = {k: None for k in EXTRACT_FIELDS}
    confidence = {k: 0.0 for k in EXTRACT_FIELDS}
    evidence = {k: "" for k in EXTRACT_FIELDS}

    a, b, ev, conf = _extract_get_window(text)
    if a:
        fields["doc_get_start"] = _fmt(a)
        confidence["doc_get_start"] = conf
        evidence["doc_get_start"] = ev
    if b:
        fields["doc_get_end"] = _fmt(b)
        confidence["doc_get_end"] = conf
        evidence["doc_get_end"] = ev

    m = _BID.search(text)
    if m:
        dt, _ = _parse_one(m.group(1))
        if dt:
            fields["bid_deadline"] = _fmt(dt)
            confidence["bid_deadline"] = 0.90
            evidence["bid_deadline"] = m.group(0)[:120]

    m = _OPEN.search(text)
    if m:
        dt, _ = _parse_one(m.group(1))
        if dt:
            fields["open_time"] = _fmt(dt)
            confidence["open_time"] = 0.85
            evidence["open_time"] = m.group(0)[:120]

    m = _BUDGET.search(text)
    if m:
        raw = m.group(1).strip()
        fields["budget_raw"] = raw
        confidence["budget_raw"] = 0.80
        evidence["budget_raw"] = m.group(0)[:120]

    m = _CODE.search(text)
    if m:
        fields["project_code"] = m.group(1)
        confidence["project_code"] = 0.85
        evidence["project_code"] = m.group(0)[:120]

    m = _BASIS.search(text)
    if m:
        fields["basis_no"] = m.group(1)
        confidence["basis_no"] = 0.85
        evidence["basis_no"] = m.group(0)[:120]

    phones = _PHONE.findall(text)
    emails = _EMAIL.findall(text)
    parts = [p[:3] + "****" + p[-4:] for p in phones]
    parts += ["***@" + e[1] for e in emails]
    if parts:
        fields["contact"] = " / ".join(sorted(set(parts)))
        confidence["contact"] = 0.95
        evidence["contact"] = "掩码后联系方式 " + str(len(set(parts))) + " 项"

    review = []
    for k in EXTRACT_FIELDS:
        v = fields[k]
        if v is None or v == "" or is_placeholder(v):
            review.append(k)

    return {
        "fields": fields,
        "confidence": confidence,
        "evidence": evidence,
        "needs_review": review,
        "hit_count": len(EXTRACT_FIELDS) - len(review),
        "total": len(EXTRACT_FIELDS),
    }


def extract_file(path):
    with open(path, "r", encoding="utf-8") as f:
        return extract_from_text(f.read())
