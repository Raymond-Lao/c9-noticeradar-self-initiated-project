# -*- coding: utf-8 -*-
"""NoticeRadar 命令行入口。

    python -m nr.cli pipeline   # 生成 CSV / JSON / ICS / 看板 / MVP
    python -m nr.cli verify     # 跑 24 项验收并重写 docs/VERIFICATION.md
    python -m nr.cli demo       # 8 个真实问题的真实输出
"""
from __future__ import annotations

import argparse
import os
import sys

from .export import build_payload, load_dataset
from .verify import DATA_PATH, OUT_DIR, RAW_DIR, run_all, run_pipeline


def cmd_pipeline(_args):
    _data, payload, paths = run_pipeline()
    c = payload["counts"]
    print("pipeline OK")
    print("  %d 条公告 -> %d 个项目；转载 %d 条；冲突 %d 处；预警 %d 条" % (
        c["records"], c["projects"], c["reprint_records"], c["conflicts"], c["alerts"]))
    for k in ("json", "csv", "ics", "html", "mvp"):
        print("  %-5s %s" % (k, paths[k]))
    print("  ics   %d 个日历事件" % paths["ics_events"])
    return 0


def cmd_verify(_args):
    checks, passed, total, _payload = run_all()
    for ck in checks:
        print("  %-4s %-6s %s" % (ck["id"], "PASS" if ck["ok"] else "FAIL", ck["label"]))
        if not ck["ok"]:
            print("        -> " + ck["detail"])
    print("  ---- %d/%d checks ----" % (passed, total))
    print("  docs/VERIFICATION.md 已重写")
    return 0 if passed == total else 1


def cmd_demo(_args):
    data = load_dataset(DATA_PATH)
    p = build_payload(data, RAW_DIR)
    c = p["counts"]
    rows = p["rows"]
    live = [r for r in rows if not r["archived"]]

    def win(r, name):
        return next((w for w in r["windows"] if w["name"] == name), None)

    print("NoticeRadar demo · 基准日 %s" % p["meta"]["as_of"])
    print("Q1 收了多少条公告、去重后几个项目？ -> %d 条 / %d 个项目（真实 %d，合成 %d）" % (
        c["records"], c["projects"], c["real_records"], c["synthetic_records"]))
    g = max(p["reprints"], key=lambda x: x["count"], default=None)
    print("Q2 哪份公告被转载最多？ -> %s：%d 条（%s）" % (
        g["project"], g["count"], "、".join(g["sources"][:3]) + "…") if g else "Q2 无转载组")
    cf = p["conflicts"][0] if p["conflicts"] else None
    print("Q3 有来源抄错时间吗，信哪个？ -> %s" % (
        "%s：官方 %s=%s，聚合 %s=%s；采用官方值" % (
            cf["field"], cf["official_id"], cf["official_value"],
            cf["other_id"], cf["other_value"]) if cf else "无冲突"))
    gw = [(r, win(r, "获取文件")) for r in live]
    gw = [(r, w) for r, w in gw if w and w["status"] == "进行中"]
    print("Q4 还有哪个项目在获取文件窗口内？ -> %s" % (
        "；".join("%s 剩 %d 天" % (r["project"], w["days_left"]) for r, w in gw) or "无"))
    dw = [(r, win(r, "递交截止")) for r in live]
    dw = sorted([(r, w) for r, w in dw if w and w["days_left"] is not None and w["days_left"] >= 0],
                key=lambda x: x[1]["days_left"])
    print("Q5 最近的递交截止？ -> %s" % (
        "%s：%s，剩 %d 天" % (dw[0][0]["project"], dw[0][1]["end"], dw[0][1]["days_left"]) if dw else "无"))
    ov = p["overrides"]
    print("Q6 有公告改过截止日吗？ -> %s" % (
        "；".join("%s：%s -> %s" % (o["project"], o["old_deadline"], o["new_deadline"]) for o in ov) or "无"))
    print("Q7 哪些字段不能信？ -> 占位/需复核 %d 条；抽取器 %d/%d 字段命中，未命中一律留空" % (
        c["needs_review"], c["extract_hits"], c["extract_total"]))
    print("Q8 有多少合成自测数据？ -> %d 条（ID 以 SYN- 开头，逐条声明）" % c["synthetic_records"])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nr", description="NoticeRadar 公告雷达")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("pipeline", help="生成全部导出物")
    sub.add_parser("verify", help="跑 24 项验收")
    sub.add_parser("demo", help="8 个真实问题的输出")
    args = ap.parse_args(argv)
    if args.cmd == "pipeline":
        return cmd_pipeline(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "demo":
        return cmd_demo(args)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
