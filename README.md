# C9 自驱项目 · 李瑞翔 · NoticeRadar 公告雷达

> 把散落在多个政府/公共资源交易网站上的公开招采公告，变成一张**会自己算截止日、认得出「同一条公告」、并且敢说「这个字段我不确定」**的个人台账。
>
> 挑战：C9 Self-Initiated Project（自驱项目）｜提交日期：2026-12-02｜覆盖 8 周计划中的 **W1–W4**（W5–W8 已排期、未到期）

## 这是什么

NoticeRadar 是一个**零第三方依赖**的本地 Python 工具 + 单文件离线看板：

- 14 条种子公告（11 条真实 + 3 条合成，逐条标注 `SYN-`），23 字段 schema
- 抽取器对真实公告正文抽取关键字段，并标出**不确定字段**（不猜、不补）
- 去重按「标题+采购人+发布日期」指纹而非公告编号（编号会脱敏，如 `E140****02693001`）
- 冲突检测：同一公告不同站点口径不一致时并列展示并标注差异（蓝燕云把截止日抄成 `2026-09-02 17:30`，官方为 `09-03 09:30`）
- 截止日按 RFC 5545 生成 `noticeradar.ics`（5 个 VEVENT，可导入日历）
- `nr verify` 自动重写 24 项验收记录，`25 个 unittest` 全绿
- MVP：`李瑞翔_C9_mvp.html`，双击即开、无外部资源、离线可用

## 快速开始

```bash
cd noticeradar
python -m unittest discover -s tests -v   # 25 tests
python -m nr verify                       # 重写 docs/VERIFICATION.md
python -m nr export                       # 生成 out/clean.json / notices.csv / noticeradar.ics / dashboard.html
```

双击 `李瑞翔_C9_mvp.html` 即可查看看板（与 `noticeradar/out/dashboard.html` 字节一致）。

## 交付物索引

| 阶段 | 文件 |
|---|---|
| 总索引 | [李瑞翔_C9_交付索引.md](李瑞翔_C9_交付索引.md) |
| 项目申请书 | [李瑞翔_C9_proposal.md](李瑞翔_C9_proposal.md) |
| 拿来主义台账（12 来源） | [李瑞翔_C9_拿来说明.md](李瑞翔_C9_拿来说明.md) |
| 主 AI 日志（13 轮/9 次驳回） | [李瑞翔_C9_AI日志.md](李瑞翔_C9_AI日志.md) |
| MVP 本体 / 说明 | [李瑞翔_C9_mvp.html](李瑞翔_C9_mvp.html) ｜ [李瑞翔_C9_mvp说明.md](李瑞翔_C9_mvp说明.md) |
| W1–W4 AAR | [W1](李瑞翔_C9_AAR_W1.md) ｜ [W2](李瑞翔_C9_AAR_W2.md) ｜ [W3](李瑞翔_C9_AAR_W3.md) ｜ [W4](李瑞翔_C9_AAR_W4.md) |
| W1–W4 产出说明 | [W1](李瑞翔_C9_W1_产出说明.md) ｜ [W2](李瑞翔_C9_W2_产出说明.md) ｜ [W3](李瑞翔_C9_W3_产出说明.md) ｜ [W4](李瑞翔_C9_W4_产出说明.md) |
| W1–W4 周 AI 日志 | [W1](李瑞翔_C9_W1_AI日志.md) ｜ [W2](李瑞翔_C9_W2_AI日志.md) ｜ [W3](李瑞翔_C9_W3_AI日志.md) ｜ [W4](李瑞翔_C9_W4_AI日志.md) |

系统本体文档：[noticeradar/README.md](noticeradar/README.md)、[SETUP.md](noticeradar/SETUP.md)、[ARCHITECTURE.md](noticeradar/ARCHITECTURE.md)、[CHANGELOG.md](noticeradar/CHANGELOG.md)、[data/SOURCES.md](noticeradar/data/SOURCES.md)、[docs/VERIFICATION.md](noticeradar/docs/VERIFICATION.md)

## 诚实声明

- W5–W8 未交付：计划中尚未到期，本仓库不含其内容，也不虚构。
- 14 条种子数据中 3 条为合成样本，文件名/编号均带 `SYN-` 标记。
- 山西某招标公告页抓取时 `WebFetch` 本地回退被禁用，未取得正文；已改用公开搜索摘要并在 `SOURCES.md`、看板与 proposal 中注明，未编造字段。
- 竞品价格（7,999–72,999 元/年）来自公开竞品文档，未独立验证，仅用于论证付费模式。
