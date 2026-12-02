# -*- coding: utf-8 -*-
"""NoticeRadar 导出器：CSV / JSON / ICS / 单文件离线 HTML 看板。

看板由脚本生成（不是手写 HTML），所以里面的每个数字都来自 pipeline 实跑结果 ——
这是 C8『文档数字漂移』那次翻车之后定下的规矩。
"""
from __future__ import annotations

import csv
import html
import json
import os
from datetime import datetime, timezone

from .dedup import find_conflicts, reprint_groups
from .deadlines import build_alerts, project_rows, resolve_as_of
from .extract import extract_file
from .schema import FIELDS, SCHEMA_VERSION, validate_dataset
from .timeline import build_timelines, correction_overrides, effective_map, phase_anomalies


def load_dataset(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_payload(data, raw_dir, as_of=None):
    """把数据集加工成看板/导出需要的单一 payload。"""
    notices = data["notices"]
    as_of_value = as_of or data.get("as_of") or "2026-12-02"
    validation = validate_dataset(data)
    rows = project_rows(notices, as_of_value)
    conflicts = find_conflicts(notices)
    reprints = reprint_groups(notices)
    alerts = build_alerts(notices, validation, as_of_value)
    anomalies = phase_anomalies(notices)
    overrides = correction_overrides(notices)
    timelines = []
    for key, items in build_timelines(notices).items():
        timelines.append({
            "project_key": key,
            "project": items[0].get("project"),
            "events": [{
                "id": i["id"], "phase": i.get("phase"),
                "publish_date": i.get("publish_date"), "source": i.get("source"),
                "source_tier": i.get("source_tier"), "source_url": i.get("source_url"),
            } for i in items],
        })

    extract_stats = []
    if raw_dir and os.path.isdir(raw_dir):
        for name in sorted(os.listdir(raw_dir)):
            if not name.endswith(".txt"):
                continue
            r = extract_file(os.path.join(raw_dir, name))
            extract_stats.append({
                "file": name,
                "hit_count": r["hit_count"],
                "total": r["total"],
                "needs_review": r["needs_review"],
                "fields": r["fields"],
            })

    real = [n for n in notices if n.get("data_origin") == "public_search"]
    synthetic = [n for n in notices if n.get("data_origin") == "synthetic"]
    live = [r for r in rows if not r["archived"]]
    return {
        "meta": {
            "schema_version": SCHEMA_VERSION,
            "as_of": as_of_value,
            "verified_on": data.get("verified_on"),
            # 固定为基准日而不是 datetime.now()：pipeline 必须可重复，
            # 否则「跑两次比对」的幂等检查会被一个时间戳假失败。
            "generated_at": as_of_value,
            "data_policy": data.get("data_policy", ""),
        },
        "counts": {
            "records": len(notices),
            "real_records": len(real),
            "synthetic_records": len(synthetic),
            "projects": len(rows),
            "live_projects": len(live),
            "official_records": len([n for n in notices if n.get("source_tier") == "official"]),
            "aggregator_records": len([n for n in notices if n.get("source_tier") == "aggregator"]),
            "reprint_groups": len(reprints),
            "reprint_records": sum(g["count"] for g in reprints),
            "conflicts": len(conflicts),
            "alerts": len(alerts),
            "validation_errors": validation["error_count"],
            "validation_warnings": validation["warning_count"],
            "needs_review": len(validation["review_ids"]),
            "extract_samples": len(extract_stats),
            "extract_hits": sum(s["hit_count"] for s in extract_stats),
            "extract_total": sum(s["total"] for s in extract_stats),
        },
        "rows": rows,
        "reprints": reprints,
        "conflicts": conflicts,
        "alerts": alerts,
        "anomalies": anomalies,
        "overrides": overrides,
        "timelines": timelines,
        "validation": {
            "error_count": validation["error_count"],
            "warning_count": validation["warning_count"],
            "review_ids": validation["review_ids"],
            "total": validation["total"],
        },
        "extract_stats": extract_stats,
        "notices": notices,
    }


def to_json(payload, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, sort_keys=True)
    return path


def to_csv(notices, path):
    cols = list(FIELDS.keys())
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for n in notices:
            w.writerow({k: ("" if n.get(k) is None else n.get(k)) for k in cols})
    return path


def _ics_dt(s):
    dt = datetime.strptime(s, "%Y-%m-%d %H:%M")
    return dt.strftime("%Y%m%dT%H%M%S")


def _ics_escape(s):
    return str(s).replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def to_ics(payload, path):
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//NoticeRadar//C9 Self-Initiated Project//CN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:NoticeRadar 招采时间窗",
    ]
    n = 0
    for row in payload["rows"]:
        if row["archived"]:
            continue
        for w in row["windows"]:
            if not w["end"] or w["status"] == "已截止":
                continue
            start = w["start"] or w["end"]
            uid = "nr-%s-%s@noticeradar.local" % (row["id"], w["name"])
            lines += [
                "BEGIN:VEVENT",
                "UID:" + uid,
                "DTSTAMP:" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
                "DTSTART:" + _ics_dt(start),
                "DTEND:" + _ics_dt(w["end"]),
                "SUMMARY:" + _ics_escape("[" + w["name"] + "] " + row["project"]),
                "DESCRIPTION:" + _ics_escape(
                    "单位:" + str(row["unit"]) + " | 来源:" + str(row["source"]) +
                    " | 生效截止:" + str(row["effective_deadline"] or "无") +
                    " | 原文:" + str(row["source_url"] or "合成数据无链接")),
                "URL:" + str(row["source_url"] or ""),
                "END:VEVENT",
            ]
            n += 1
    lines.append("END:VCALENDAR")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(lines) + "\r\n")
    return path, n


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NoticeRadar · 公告雷达 | 李瑞翔 C9 MVP</title>
<style>
  :root{--bg:#f6f7f9;--card:#fff;--ink:#1c2430;--muted:#687384;--line:#e3e7ed;--accent:#2b5c8a;--p0:#b5453b;--p1:#b8792a;--p2:#4a6b88;--ok:#2f6f52;}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif;line-height:1.6;font-size:14px}
  .wrap{max-width:1180px;margin:0 auto;padding:28px 20px 60px}
  header{border-bottom:2px solid var(--ink);padding-bottom:16px;margin-bottom:22px}
  h1{font-size:24px;margin:0 0 6px;letter-spacing:.3px}
  .sub{color:var(--muted);font-size:13px}
  h2{font-size:16px;margin:28px 0 12px;padding-left:10px;border-left:3px solid var(--accent)}
  .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:12px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
  .card .n{font-size:26px;font-weight:650;line-height:1.2;font-variant-numeric:tabular-nums}
  .card .l{color:var(--muted);font-size:12px;margin-top:4px}
  table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden;font-size:13px}
  th{background:#eef1f5;text-align:left;padding:9px 10px;font-weight:600;color:#3c4757;white-space:nowrap;border-bottom:1px solid var(--line)}
  td{padding:9px 10px;border-bottom:1px solid #f0f2f5;vertical-align:top}
  tr:last-child td{border-bottom:none}
  tbody tr:hover{background:#fafbfd}
  .tag{display:inline-block;padding:1px 7px;border-radius:4px;font-size:11px;line-height:1.7;white-space:nowrap}
  .t-live{background:#e7f0ea;color:var(--ok)} .t-done{background:#eef0f3;color:#77808e}
  .t-off{background:#e8eef6;color:var(--accent)} .t-agg{background:#f3efe8;color:#8a6a3a}
  .t-p0{background:#fbeae8;color:var(--p0)} .t-p1{background:#fbf2e4;color:var(--p1)} .t-p2{background:#eaf0f6;color:var(--p2)}
  .t-warn{background:#fbf2e4;color:var(--p1)}
  a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
  .muted{color:var(--muted)} .small{font-size:12px}
  .box{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin-bottom:12px}
  .box.conflict{border-left:4px solid var(--p0)}
  .box.notice{border-left:4px solid var(--accent);background:#f9fbfd}
  .filters{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
  select,button{font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:#fff;color:var(--ink)}
  button{cursor:pointer;background:var(--accent);color:#fff;border-color:var(--accent)}
  button.ghost{background:#fff;color:var(--ink)}
  .win{font-variant-numeric:tabular-nums;white-space:nowrap}
  .timeline{list-style:none;padding:0;margin:0}
  .timeline li{padding:7px 0 7px 16px;border-left:2px solid var(--line);position:relative}
  .timeline li:before{content:"";position:absolute;left:-5px;top:14px;width:8px;height:8px;border-radius:50%;background:var(--accent)}
  footer{margin-top:34px;padding-top:16px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}
  code{background:#eef1f5;padding:1px 5px;border-radius:3px;font-size:12px}
  .cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}
  @media(max-width:820px){.cols{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>NoticeRadar · 公告雷达</h1>
  <div class="sub">李瑞翔 · C9 自驱项目 MVP（第一周可展示产出）｜核验基准日 <b id="asof"></b>｜本页由 <code>nr verify</code> 自动生成，双击即可离线打开</div>
</header>

<h2>1. 一眼看现状</h2>
<div class="cards" id="cards"></div>

<h2>2. 预警（按级别，已做降噪）</h2>
<div id="alerts"></div>

<h2>3. 项目台账（去重后的主记录）</h2>
<div class="filters">
  <label>单位 <select id="f-unit"></select></label>
  <label>状态 <select id="f-status"><option value="">全部</option><option value="进行中">进行中</option><option value="已截止">已截止</option><option value="无时间窗">无时间窗</option></select></label>
  <label><input type="checkbox" id="f-live"> 只看未归档</label>
  <button class="ghost" id="reset">重置</button>
  <span class="muted small" id="rowcount"></span>
</div>
<table id="main"><thead><tr>
  <th>项目 / 单位</th><th>阶段</th><th>记录数</th><th>生效递交截止</th><th>剩余</th><th>获取文件窗口</th><th>来源</th>
</tr></thead><tbody></tbody></table>

<h2>4. 去重：同一份公告被转载了几次</h2>
<div id="reprints"></div>

<h2>5. 来源冲突（官方优先）</h2>
<div id="conflicts"></div>

<h2>6. 项目生命周期时间线</h2>
<div id="timelines"></div>

<h2>7. 规则抽取器在真实正文上的表现</h2>
<div id="extract"></div>

<div class="cols">
  <div>
    <h2>8. 数据口径与诚实声明</h2>
    <div class="box notice" id="policy"></div>
  </div>
  <div>
    <h2>9. 怎么用 / 怎么复现</h2>
    <div class="box" id="usage"></div>
  </div>
</div>

<footer>
  NoticeRadar · C9 Self-Initiated Project · 李瑞翔 · 数据基准日 <span id="gen"></span> ·
  纯标准库、零第三方依赖、无网络请求。本页所有数字来自本目录 <code>noticeradar/out/clean.json</code>，
  由 <code>python -m nr.cli verify</code> 重新生成。
</footer>
</div>

<script type="application/json" id="nr-data">__DATA__</script>
<script>
(function(){
  var D = JSON.parse(document.getElementById('nr-data').textContent);
  var esc = function(s){ return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];}); };
  var $ = function(id){ return document.getElementById(id); };
  $('asof').textContent = D.meta.as_of;
  $('gen').textContent = D.meta.generated_at;

  var C = D.counts;
  var cards = [
    ['收录公告', C.records], ['其中真实', C.real_records], ['合成自测', C.synthetic_records],
    ['去重后项目', C.projects], ['进行中项目', C.live_projects],
    ['转载记录', C.reprint_records], ['来源冲突', C.conflicts], ['预警', C.alerts],
    ['校验错误', C.validation_errors], ['需人工复核', C.needs_review]
  ];
  $('cards').innerHTML = cards.map(function(x){ return '<div class="card"><div class="n">'+x[1]+'</div><div class="l">'+esc(x[0])+'</div></div>'; }).join('');

  var lv = {'P0':'t-p0','P1':'t-p1','P2':'t-p2'};
  $('alerts').innerHTML = D.alerts.length ? D.alerts.map(function(a){
    return '<div class="box"><span class="tag '+lv[a.level]+'">'+a.level+'</span> <b>'+esc(a.project)+'</b> · '+esc(a.message)+
      '<div class="small muted" style="margin-top:5px">依据：'+esc(a.evidence)+'</div>'+
      '<div class="small" style="margin-top:3px">建议动作：'+esc(a.action)+'</div></div>';
  }).join('') : '<div class="box">本周无预警。</div>';

  var rows = D.rows.slice();
  var units = Array.from(new Set(rows.map(function(r){return r.unit;})));
  $('f-unit').innerHTML = '<option value="">全部</option>' + units.map(function(u){return '<option value="'+esc(u)+'">'+esc(u)+'</option>';}).join('');
  function statusOf(r){ var w=r.windows.find(function(x){return x.name==='递交截止';}); return w?w.status:'无时间窗'; }
  function render(){
    var u=$('f-unit').value, s=$('f-status').value, live=$('f-live').checked;
    var list = rows.filter(function(r){
      return (!u||r.unit===u) && (!s||statusOf(r)===s) && (!live||!r.archived);
    });
    $('rowcount').textContent = '显示 '+list.length+' / '+rows.length+' 个项目';
    document.querySelector('#main tbody').innerHTML = list.map(function(r){
      var dw = r.windows.find(function(x){return x.name==='递交截止';});
      var gw = r.windows.find(function(x){return x.name==='获取文件';});
      var st = dw?dw.status:'无时间窗';
      var tag = st==='进行中'?'t-live':'t-done';
      var d = (dw && dw.days_left!=null) ? (dw.days_left>=0? dw.days_left+' 天':'已过 '+(-dw.days_left)+' 天') : '—';
      var link = r.source_url ? '<a href="'+esc(r.source_url)+'" target="_blank" rel="noopener">'+esc(r.source)+'</a>' : '<span class="muted">'+esc(r.source)+'</span>';
      return '<tr><td><b>'+esc(r.project)+'</b>'+(r.lot?' <span class="muted">('+esc(r.lot)+')</span>':'')+
        '<div class="small muted">'+esc(r.unit)+'</div></td>'+
        '<td><span class="tag '+(r.source_tier==='official'?'t-off':'t-agg')+'">'+esc(r.source_tier)+'</span><div class="small muted">'+esc((r.phases||[]).join(' / '))+'</div></td>'+
        '<td class="win">'+r.record_count+'</td>'+
        '<td class="win">'+(r.effective_deadline?esc(r.effective_deadline):'—')+'<div class="small muted">来源 '+esc(r.effective_source_id||'—')+'</div></td>'+
        '<td><span class="tag '+tag+'">'+esc(st)+'</span><div class="small win">'+esc(d)+'</div></td>'+
        '<td class="win small">'+(gw&&gw.start?esc(gw.start)+'<br>→ '+esc(gw.end):'—')+'</td>'+
        '<td class="small">'+link+'</td></tr>';
    }).join('') || '<tr><td colspan="7" class="muted">没有符合条件的记录</td></tr>';
  }
  ['f-unit','f-status','f-live'].forEach(function(id){ $(id).addEventListener('change',render); });
  $('reset').addEventListener('click',function(){ $('f-unit').value=''; $('f-status').value=''; $('f-live').checked=false; render(); });
  render();

  $('reprints').innerHTML = D.reprints.length ? '<table><thead><tr><th>项目 / 阶段</th><th>条数</th><th>官方基准</th><th>转载站点</th></tr></thead><tbody>'+
    D.reprints.map(function(g){ return '<tr><td><b>'+esc(g.project)+'</b><div class="small muted">'+esc(g.phase)+'</div></td>'+
      '<td class="win">'+g.count+'</td><td>'+esc(g.official.join(', ')||'无')+'</td><td class="small">'+esc(g.sources.join('、'))+'</td></tr>'; }).join('')+
    '</tbody></table><div class="small muted" style="margin-top:8px">这些记录在主表里只算 1 个项目；点开时间线仍可逐条回查原文。</div>' : '<div class="box">无转载组。</div>';

  $('conflicts').innerHTML = D.conflicts.length ? D.conflicts.map(function(c){
    return '<div class="box conflict"><b>'+esc(c.project)+'</b> · '+esc(c.phase)+' · 字段 <code>'+esc(c.field)+'</code>'+
      '<div class="small" style="margin-top:5px">官方 '+esc(c.official_id)+'（'+esc(c.official_source)+'）：<b>'+esc(c.official_value)+
      '</b>　｜　聚合 '+esc(c.other_id)+'（'+esc(c.other_source)+'）：<b>'+esc(c.other_value)+'</b></div>'+
      '<div class="small muted" style="margin-top:3px">处理：'+esc(c.resolution)+'</div></div>';
  }).join('') : '<div class="box">未发现关键字段冲突。</div>';

  $('timelines').innerHTML = D.timelines.map(function(t){
    return '<div class="box"><b>'+esc(t.project)+'</b><ul class="timeline">'+t.events.map(function(e){
      var l = e.source_url ? '<a href="'+esc(e.source_url)+'" target="_blank" rel="noopener">'+esc(e.source)+'</a>' : esc(e.source);
      return '<li><span class="tag '+(e.source_tier==='official'?'t-off':'t-agg')+'">'+esc(e.source_tier)+'</span> '+
        esc(e.phase)+' · <span class="win small">'+esc(e.publish_date)+'</span> · '+l+' <span class="small muted">'+esc(e.id)+'</span></li>';
    }).join('')+'</ul></div>';
  }).join('');

  $('extract').innerHTML = '<table><thead><tr><th>正文样本</th><th>命中字段</th><th>覆盖率</th><th>需人工复核（未命中/占位）</th></tr></thead><tbody>'+
    D.extract_stats.map(function(s){
      var pct = Math.round(s.hit_count/s.total*100);
      return '<tr><td><code>'+esc(s.file)+'</code></td><td class="win">'+s.hit_count+' / '+s.total+'</td>'+
        '<td><b>'+pct+'%</b></td><td class="small">'+(s.needs_review.length?esc(s.needs_review.join(', ')):'<span class="muted">无</span>')+'</td></tr>';
    }).join('')+'</tbody></table>'+
    '<div class="small muted" style="margin-top:8px">合计 '+C.extract_hits+' / '+C.extract_total+' 字段命中。抽取器是规则方法：未命中一律留空并标记，绝不猜日期。三份正文均为 2026-12-02 公开页面摘录，用于算法自测。</div>';

  $('policy').innerHTML =
    '<div class="small">'+esc(D.meta.data_policy)+'</div><ul class="small" style="padding-left:18px;margin:10px 0 0">'+
    '<li>共 <b>'+C.records+'</b> 条记录：真实公开条目 <b>'+C.real_records+'</b> 条，合成自测条目 <b>'+C.synthetic_records+'</b> 条（ID 以 <code>SYN-</code> 开头，已在数据中逐条声明）。</li>'+
    '<li>联系人手机号与邮箱已掩码；本页不展示任何未掩码个人联系方式。</li>'+
    '<li><code>0.000000 万元</code> 这类原文占位值被识别为「未填」，不参与任何金额统计。</li>'+
    '<li>字段为公开页面摘录，<b>以各官方平台原文为准</b>；本工具只做个人台账与提醒，不提供投标建议、不做资质判断。</li>'+
    '<li>校验错误 <b>'+C.validation_errors+'</b>，需人工复核 <b>'+C.needs_review+'</b> 条；这些数字由 <code>nr verify</code> 实跑得出。</li></ul>';

  $('usage').innerHTML = '<ol class="small" style="padding-left:18px;margin:0">'+
    '<li>双击本文件即可查看，<b>无需 Python、无需联网、无需安装</b>。</li>'+
    '<li>更新数据：编辑 <code>noticeradar/data/notices.json</code>，按 <code>data/SCHEMA.md</code> 填字段；新公告正文放 <code>data/raw/</code> 供抽取器自测。</li>'+
    '<li>在本目录执行 <code>python -m nr.cli pipeline</code> 重新生成 CSV / JSON / ICS 与本页。</li>'+
    '<li>执行 <code>python -m nr.cli verify</code> 跑全部验收项并重写 <code>docs/VERIFICATION.md</code>。</li>'+
    '<li>把 <code>out/noticeradar.ics</code> 导入日历，即可收到获取文件窗口与递交截止提醒。</li>'+
    '<li>公开渠道：Elite20 群 + GitHub 仓库（见 AAR 中的公开链接记录）。</li></ol>';
})();
</script>
</body>
</html>
"""


def to_html(payload, path):
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    out = _HTML_TEMPLATE.replace("__DATA__", blob)
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
    return path


def export_all(payload, outdir, mvp_path=None):
    os.makedirs(outdir, exist_ok=True)
    paths = {}
    paths["json"] = to_json(payload, os.path.join(outdir, "clean.json"))
    paths["csv"] = to_csv(payload["notices"], os.path.join(outdir, "notices.csv"))
    ics_path, ics_n = to_ics(payload, os.path.join(outdir, "noticeradar.ics"))
    paths["ics"] = ics_path
    paths["ics_events"] = ics_n
    paths["html"] = to_html(payload, os.path.join(outdir, "dashboard.html"))
    if mvp_path:
        paths["mvp"] = to_html(payload, mvp_path)
    return paths
