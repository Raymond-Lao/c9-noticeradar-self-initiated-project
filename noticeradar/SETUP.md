# NoticeRadar 安装与使用说明

## 0. 需要装什么

**什么都不用装。**

- Python 3.9 或更高版本（只用标准库：`json` / `csv` / `re` / `datetime` / `hashlib` / `unittest` / `argparse`）
- 不需要 `pip install`，不需要虚拟环境，不需要数据库，不需要联网
- Windows / macOS / Linux 均可

验证环境：

```bash
python --version
```

本机可用（已装好、无需重复安装）的解释器：

```bash
C:/Users/lrx/.workbuddy/binaries/python/envs/default/Scripts/python.exe
```

---

## 1. 三条命令

在 `noticeradar/` 目录下执行：

```bash
python -m nr.cli pipeline
python -m nr.cli verify
python -m nr.cli demo
```

若从别的目录运行，把项目根目录加进模块搜索路径即可：

```bash
# Windows (PowerShell)
$env:PYTHONPATH = ".<你的路径>\noticeradar"; python -m nr.cli pipeline

# macOS / Linux / Git Bash
PYTHONPATH=/path/to/noticeradar python -m nr.cli pipeline
```

| 命令 | 做什么 | 产物 |
|---|---|---|
| `pipeline` | 读数据 → 校验 → 去重 → 算时间窗 → 导出 | `out/clean.json`、`out/notices.csv`、`out/noticeradar.ics`、`out/dashboard.html`、`../李瑞翔_C9_mvp.html` |
| `verify` | 先跑一次 pipeline，再执行 24 项检查，最后**重写**验收文档 | `docs/VERIFICATION.md`；终端输出 PASS/FAIL |
| `demo` | 打印 8 个真实问题的真实答案 | 终端文本 |

预期结尾：`---- 24/24 checks ----` 与 `Ran 25 tests ... OK`。

---

## 2. 怎么看结果（不用命令行也能看）

直接**双击 `../李瑞翔_C9_mvp.html`**。它是单文件 HTML：数据内联、样式内联、脚本内联，没有外部资源请求，断网也能打开。

页面分 9 块：

1. 一眼看现状（10 个数字卡片）
2. 预警（P0/P1/P2 分级，每条带依据和建议动作）
3. 项目台账（可按单位 / 状态 / 是否归档筛选）
4. 去重视图（同一公告被哪些站转载过）
5. 来源冲突（官方值与聚合值并列，标明采用哪个）
6. 项目生命周期时间线（逐阶段可点回原文）
7. 规则抽取器在 3 份真实正文上的命中情况
8. 数据口径与诚实声明
9. 怎么用 / 怎么复现

---

## 3. 录入一条新公告

编辑 `data/notices.json`，在 `notices` 数组里加一个对象。字段含义见 `data/SCHEMA.md`，最少的必填集合：

```json
{
  "id": "SX273-A-10",
  "unit": "国家粮食和物资储备局山西局二七三处",
  "project": "项目名（不要带标段）",
  "lot": "1标段",
  "phase": "招标公告",
  "publish_date": "2026-12-10 09:00",
  "source": "山西省公共资源交易平台(省本级)",
  "source_tier": "official",
  "source_url": "https://...",
  "doc_get_start": "2026-12-10 09:00",
  "doc_get_end": "2026-12-17 17:00",
  "bid_deadline": "2026-12-30 09:30",
  "open_time": "2026-12-30 09:30",
  "budget_raw": "120.00 万元",
  "project_code": "",
  "basis_no": "",
  "contact": "",
  "parent_id": null,
  "data_origin": "public_search",
  "verified_on": "2026-12-10",
  "synthetic_note": "",
  "archived": false,
  "notes": "核验记录与口径说明"
}
```

规则：

- 日期统一 `YYYY-MM-DD HH:MM` 或 `YYYY-MM-DD`；**不确定就填 `null`，不要猜**。
- `source_tier` 只能是 `official` 或 `aggregator`。同阶段有官方值时，聚合值只作线索、不进台账。
- `budget_raw` 保留原文（含单位与括号写法），不要自己换算成数字。
- `contact` 里的手机号 / 邮箱必须先掩码（`151****2366`、`***@domain`）；`verify` 的 V05 会扫全库，未掩码会直接 FAIL。
- 更正公告填 `phase: "更正公告"` 且 `parent_id` 指向原公告 ID，新的 `bid_deadline` 会覆盖旧的。
- 自测用的构造记录必须 `data_origin: "synthetic"` 且写清 `synthetic_note`，`source_url` 留空。

改完执行 `python -m nr.cli pipeline`，看板与所有导出物会一起刷新。

---

## 4. 让抽取器自测（可选）

把公告正文纯文本存到 `data/raw/*.txt`（UTF-8），`pipeline` 会自动跑 `extract.py` 并在看板第 7 块显示命中率。现有的 3 份样本是 2026-12-02 的公开页面摘录，用途仅是算法自测。

命中率低不是失败 —— **未命中会被标 `needs_review`，这正是设计**。想提高覆盖率，请改 `nr/extract.py` 里的 `SIGNAL_TABLE`（先改信号表，再改正则），然后跑 `verify` 看 V15/V16 是否仍通过。

---

## 5. 导出到日历

`out/noticeradar.ics` 是标准 RFC 5545 文本（CRLF 换行），包含未归档且未过期的时间窗事件。导入方式：

- Outlook：文件 → 打开和导出 → 导入/导出 → 从另一程序或文件导入 → iCalendar
- 苹果日历 / Google 日历：直接双击 `.ics` 或拖入
- 手机：把文件发给自己后用日历应用打开

事件标题形如 `[递交截止] 一体化物业服务项目`，描述里带官方原文链接。更正公告覆盖旧日期后，重新跑一次 `pipeline` 即可得到新 `.ics`。

---

## 6. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `ModuleNotFoundError: No module named 'nr'` | 没在 `noticeradar/` 目录运行；按第 1 节设置 `PYTHONPATH` |
| `verify` 里 V20 FAIL | `../李瑞翔_C9_mvp.html` 被手工改过；跑一次 `pipeline` 会由脚本重新生成，两者应完全一致 |
| `verify` 里 V05 FAIL | 新录入的 `contact` 含未掩码手机号/邮箱；掩码后重跑 |
| `verify` 里 V21 FAIL | `clean.json` 两次不一致；检查是否有人把 `datetime.now()` 写进了 payload（本项目刻意固定为基准日） |
| 看板数字和文档对不上 | 只改了文档没跑 `pipeline`；所有数字以 `docs/VERIFICATION.md` 为准，它由脚本重写 |
| 中文乱码 | 用 UTF-8 编辑 `notices.json`；CSV 导出带 BOM（`utf-8-sig`），Excel 直接打开不乱码 |

---

## 7. 复现全部结论（给别人验收用）

```bash
cd noticeradar
python -m nr.cli pipeline
python -m nr.cli verify
python -m nr.cli demo
python -m unittest discover -s tests -v
```

四条命令跑完，应该看到：`24/24 checks`、`Ran 25 tests ... OK`、8 个 demo 答案、`docs/VERIFICATION.md` 被重写。
