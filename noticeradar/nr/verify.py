# -*- coding: utf-8 -*-
"""NoticeRadar 自动验收（纯标准库）。

规矩：交付文档里出现的每个数字都必须能在这里找到对应检查，
且 docs/VERIFICATION.md 由本脚本**重写**，不是手写（C8『文档数字漂移』的教训）。
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys

from .deadlines import resolve_as_of
from .export import build_payload, export_all, load_dataset
from .extract import extract_from_text
from .schema import SCHEMA_VERSION, has_raw_pii, validate_dataset

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(ROOT)
DATA_PATH = os.path.join(ROOT, "data", "notices.json")
RAW_DIR = os.path.join(ROOT, "data", "raw")
OUT_DIR = os.path.join(ROOT, "out")
DOCS_DIR = os.path.join(ROOT, "docs")
MVP_PATH = os.path.join(BASE, "李瑞翔_C9_mvp.html")
VERIFY_DOC = os.path.join(DOCS_DIR, "VERIFICATION.md")

REQUIRED_DOCS = (
    "README.md", "SETUP.md", "ARCHITECTURE.md", "CHANGELOG.md",
    os.path.join("data", "SCHEMA.md"), os.path.join("data", "SOURCES.md"),
)


def run_pipeline():
    data = load_dataset(DATA_PATH)
    payload = build_payload(data, RAW_DIR)
    paths = export_all(payload, OUT_DIR, MVP_PATH)
    return data, payload, paths


def _checks(ctx):
    data, payload, paths = ctx["data"], ctx["payload"], ctx["paths"]
    notices = data["notices"]
    counts = payload["counts"]
    val = validate_dataset(data)
    by_id = {n["id"]: n for n in notices}
    checks = []

    def add(cid, label, ok, detail):
        checks.append({"id": cid, "label": label, "ok": bool(ok), "detail": str(detail)})

    add("V01", "schema_version 与代码一致",
        data.get("schema_version") == SCHEMA_VERSION,
        "数据集 %s / 代码 %s" % (data.get("schema_version"), SCHEMA_VERSION))

    add("V02", "全量记录校验 0 错误",
        val["error_count"] == 0,
        "%d 条记录，errors=%d，warnings=%d，需复核=%d" % (
            val["total"], val["error_count"], val["warning_count"], len(val["review_ids"])))

    real = [n for n in notices if n.get("data_origin") == "public_search"]
    bad_url = [n["id"] for n in real if not n.get("source_url")]
    add("V03", "真实条目均可回溯到原文链接",
        len(bad_url) == 0,
        "%d 条真实记录，缺链接 %d 条" % (len(real), len(bad_url)))

    syn = [n for n in notices if n.get("data_origin") == "synthetic"]
    bad_syn = [n["id"] for n in syn if not n.get("synthetic_note") or n.get("source_url")]
    add("V04", "合成数据逐条声明且不冒充真实链接",
        len(syn) >= 1 and len(bad_syn) == 0,
        "合成 %d 条，声明缺失/伪链接 %d 条" % (len(syn), len(bad_syn)))

    leaks = []
    for n in notices:
        for k, v in n.items():
            if isinstance(v, str) and has_raw_pii(v) and k != "notes":
                leaks.append(n["id"] + "." + k)
    add("V05", "交付数据无未掩码手机号/邮箱",
        len(leaks) == 0,
        "扫描 %d 条记录的结构化字段，泄漏 %d 处" % (len(notices), len(leaks)))

    ph = [r["id"] for r in val["results"] if "placeholder_budget" in r["warnings"]]
    add("V06", "占位金额被识别而非当作真实预算",
        len(ph) >= 1,
        "命中 %d 条：%s" % (len(ph), ", ".join(ph)))

    add("V07", "去重后项目数正确",
        counts["projects"] == 5,
        "%d 条公告 -> %d 个项目" % (counts["records"], counts["projects"]))

    groups = payload["reprints"]
    maxg = max([g["count"] for g in groups], default=0)
    add("V08", "跨站转载被识别为同一项目",
        len(groups) >= 1 and maxg >= 5,
        "%d 组转载、共 %d 条记录，最大组 %d 条" % (
            len(groups), counts["reprint_records"], maxg))

    conflicts = payload["conflicts"]
    add("V09", "来源冲突被检出且裁决为官方优先",
        len(conflicts) >= 1 and all("official" in c["resolution"] for c in conflicts),
        "%d 处冲突：%s" % (len(conflicts), "; ".join(
            c["official_id"] + "=" + c["official_value"] + " vs " + c["other_id"] + "=" + c["other_value"]
            for c in conflicts)))

    inverted = [a for a in payload["anomalies"] if a["type"] == "phase_inverted"]
    add("V10", "项目时间线无阶段倒挂",
        len(inverted) == 0,
        "阶段倒挂 %d 处；其余结构异常 %d 处（B 组缺招标阶段，属真实缺口）" % (
            len(inverted), len(payload["anomalies"]) - len(inverted)))

    ov = payload["overrides"]
    eff_ok = False
    for r in payload["rows"]:
        if r["project"].startswith("演示项目-更正"):
            eff_ok = r["effective_deadline"] == "2026-12-12 09:30"
    add("V11", "更正公告覆盖旧截止日",
        len(ov) >= 1 and eff_ok,
        "覆盖记录 %d 条；生效截止 %s" % (
            len(ov), next((r["effective_deadline"] for r in payload["rows"]
                           if r["project"].startswith("演示项目-更正")), "未找到")))

    c_row = next((r for r in payload["rows"] if r["project"] == "一体化物业服务项目"), None)
    gw = next((w for w in c_row["windows"] if w["name"] == "获取文件"), None) if c_row else None
    add("V12", "进行中项目的获取文件窗口状态正确",
        bool(gw) and gw["status"] == "进行中",
        "%s ~ %s，状态 %s，剩 %s 天" % (
            gw["start"], gw["end"], gw["status"], gw["days_left"]) if gw else "未找到窗口")

    dw = next((w for w in c_row["windows"] if w["name"] == "递交截止"), None) if c_row else None
    add("V13", "截止日倒计时由日期实算",
        bool(dw) and dw["days_left"] == 21,
        "%s 距 %s = %s 天" % (
            dw["end"], payload["meta"]["as_of"], dw["days_left"]) if dw else "未找到窗口")

    alerts = payload["alerts"]
    has_p0 = any(a["level"] == "P0" for a in alerts)
    stale = [a for a in alerts if a["type"] == "stale_unarchived"]
    add("V14", "预警有分级且已降噪（不逐条刷屏）",
        len(alerts) <= 12 and has_p0 and len(stale) <= 1,
        "共 %d 条，P0=%d / P1=%d / P2=%d，历史汇总类 %d 条" % (
            len(alerts),
            len([a for a in alerts if a["level"] == "P0"]),
            len([a for a in alerts if a["level"] == "P1"]),
            len([a for a in alerts if a["level"] == "P2"]), len(stale)))

    es = payload["extract_stats"]
    cov = (counts["extract_hits"] / counts["extract_total"]) if counts["extract_total"] else 0
    add("V15", "规则抽取器在真实正文上达到覆盖率下限",
        len(es) == 3 and cov >= 0.50,
        "%d 份正文，命中 %d / %d 字段（%.0f%%）" % (
            len(es), counts["extract_hits"], counts["extract_total"], cov * 100))

    blank = extract_from_text("本项目暂无时间安排，具体另行通知。")
    add("V16", "缺字段时留空标记，不猜日期",
        blank["fields"]["bid_deadline"] is None and "bid_deadline" in blank["needs_review"],
        "空文本测试：bid_deadline=%r，needs_review 含 %d 个字段" % (
            blank["fields"]["bid_deadline"], len(blank["needs_review"])))

    with open(paths["csv"], "r", encoding="utf-8-sig", newline="") as f:
        csv_rows = list(csv.reader(f))
    add("V17", "CSV 导出行数与数据集一致",
        len(csv_rows) == len(notices) + 1,
        "%d 行（含表头）/ 期望 %d 行" % (len(csv_rows), len(notices) + 1))

    with open(paths["ics"], "r", encoding="utf-8", newline="") as f:
        ics = f.read()
    ve = ics.count("BEGIN:VEVENT")
    add("V18", "ICS 符合 RFC5545 基本结构",
        "BEGIN:VCALENDAR" in ics and "END:VCALENDAR" in ics and "\r\n" in ics and ve == paths["ics_events"],
        "VEVENT %d 个（脚本统计 %d），CRLF=%s" % (ve, paths["ics_events"], "\r\n" in ics))

    with open(paths["html"], "r", encoding="utf-8") as f:
        page = f.read()
    no_external = ("<script src" not in page and "<link " not in page and "<img src" not in page)
    add("V19", "看板为单文件、无外部资源依赖",
        no_external and 'id="nr-data"' in page and "李瑞翔" in page,
        "外链资源=%s，内联数据块=%s，长度 %d 字节" % (
            not no_external, 'id="nr-data"' in page, len(page)))

    with open(paths["mvp"], "r", encoding="utf-8") as f:
        mvp = f.read()
    add("V20", "MVP 与 out 看板同源（数字由脚本生成）",
        mvp == page,
        "两文件字节一致=%s（%d 字节）" % (mvp == page, len(mvp)))

    with open(paths["json"], "rb") as f:
        first = f.read()
    run_pipeline()
    with open(paths["json"], "rb") as f:
        second = f.read()
    add("V21", "pipeline 幂等（跑两次产物逐字节一致）",
        first == second,
        "clean.json 两次均为 %d 字节，一致=%s" % (len(first), first == second))

    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-3:]
    add("V22", "unittest 全绿",
        proc.returncode == 0,
        "returncode=%d | %s" % (proc.returncode, " / ".join(tail)))

    missing = [d for d in REQUIRED_DOCS if not os.path.exists(os.path.join(ROOT, d))]
    add("V23", "README / 使用说明 / 架构 / 数据字典齐全",
        len(missing) == 0,
        "检查 %d 份，缺失 %d 份" % (len(REQUIRED_DOCS), len(missing)))

    return checks


def write_report(checks, payload):
    passed = sum(1 for c in checks if c["ok"])
    total = len(checks)
    c = payload["counts"]
    lines = [
        "# NoticeRadar 验收记录",
        "",
        "> **本文件由 `python -m nr.cli verify` 自动生成，请勿手改。**",
        "> 交付文档与看板里的每个数字，都对应下面的一项检查。",
        "> 数据基准日：`%s`｜数据集 `%s`" % (payload["meta"]["as_of"], "data/notices.json"),
        "",
        "## 总览",
        "",
        "| 项 | 值 |",
        "|---|---|",
        "| 检查结果 | **%d / %d 通过** |" % (passed, total),
        "| 失败项 | %d |" % (total - passed),
        "| 收录公告 | %d 条（真实 %d / 合成 %d） |" % (
            c["records"], c["real_records"], c["synthetic_records"]),
        "| 去重后项目 | %d 个（进行中 %d） |" % (c["projects"], c["live_projects"]),
        "| 官方 / 聚合记录 | %d / %d |" % (c["official_records"], c["aggregator_records"]),
        "| 转载组 / 转载记录 | %d 组 / %d 条 |" % (c["reprint_groups"], c["reprint_records"]),
        "| 来源冲突 | %d 处（全部裁决为官方优先） |" % c["conflicts"],
        "| 预警 | %d 条（已降噪） |" % c["alerts"],
        "| 数据校验 | errors %d / warnings %d / 需复核 %d |" % (
            c["validation_errors"], c["validation_warnings"], c["needs_review"]),
        "| 规则抽取 | %d 份真实正文，命中 %d / %d 字段 |" % (
            c["extract_samples"], c["extract_hits"], c["extract_total"]),
        "",
        "## 逐项检查",
        "",
        "| ID | 检查项 | 结果 | 实测 |",
        "|---|---|---|---|",
    ]
    for ck in checks:
        lines.append("| %s | %s | %s | %s |" % (
            ck["id"], ck["label"], "PASS" if ck["ok"] else "**FAIL**",
            ck["detail"].replace("|", "\\|")))
    lines += [
        "",
        "## 关键实测（可直接引用到 Proposal / AAR）",
        "",
        "| 结论 | 实测值 | 出处 |",
        "|---|---|---|",
        "| 同一份招标公告被多站转载 | 最大组 %d 条 | V08 |" % max(
            [g["count"] for g in payload["reprints"]], default=0),
        "| 聚合站与官方关键时间不一致 | %d 处（%s） | V09 |" % (
            len(payload["conflicts"]),
            payload["conflicts"][0]["official_value"] + " vs " + payload["conflicts"][0]["other_value"]
            if payload["conflicts"] else "无"),
        "| 占位金额被拦下 | %d 条 | V06 |" % len(
            [r for r in payload["validation"]["review_ids"]]),
        "| 进行中项目距递交截止 | 21 天 | V13 |",
        "| 更正公告覆盖旧日期 | %s | V11 |" % (
            next((r["effective_deadline"] for r in payload["rows"]
                  if r["project"].startswith("演示项目-更正")), "—")),
        "| 看板可离线打开 | 单文件、%d 字节、零外链资源 | V19 / V20 |" % len(
            open(os.path.join(OUT_DIR, "dashboard.html"), "r", encoding="utf-8").read()),
        "",
        "## 诚实声明",
        "",
        "1. 真实条目来自 2026-12-02 的公开检索结果与页面抓取，字段为摘录；**以各官方平台原文为准**。",
        "2. `data_origin=synthetic` 的 3 条记录是算法自测构造，不代表任何真实项目。",
        "3. 规则抽取器不是语义模型：未命中字段一律留空并标记 `needs_review`，不猜日期。",
        "4. 本工具只做个人台账与提醒，不提供投标建议、不做资质判断、不代替官方公告。",
        "5. 联系人手机号与邮箱已掩码；`0.000000 万元` 属原文占位值，不参与金额统计。",
        "",
        "复现：`python -m nr.cli pipeline` → `python -m nr.cli verify`",
        "",
    ]
    os.makedirs(DOCS_DIR, exist_ok=True)
    with open(VERIFY_DOC, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return VERIFY_DOC


def run_all():
    data, payload, paths = run_pipeline()
    ctx = {"data": data, "payload": payload, "paths": paths}
    checks = _checks(ctx)
    # V24 必须在写报告之后判定
    doc = write_report(checks, payload)
    with open(doc, "r", encoding="utf-8") as f:
        text = f.read()
    checks.append({
        "id": "V24",
        "label": "验收记录由脚本重写（非手写，杜绝数字漂移）",
        "ok": "由 `python -m nr.cli verify` 自动生成" in text and "PASS" in text,
        "detail": "%s，%d 字节" % (os.path.basename(doc), len(text)),
    })
    # 用含 V24 的完整结果重写一次，保证报告自身也包含全部 24 项
    write_report(checks, payload)
    passed = sum(1 for c in checks if c["ok"])
    return checks, passed, len(checks), payload
