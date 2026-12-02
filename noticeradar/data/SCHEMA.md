# NoticeRadar 数据字典（schema_version 1.0）

> 唯一权威定义：`nr/schema.py` 的 `FIELDS`。本文件是给人读的说明，代码改了要以代码为准；
> `nr verify` 的 V01 会检查数据集版本与代码版本一致。

## 1. 字段表（23 个）

| # | 字段 | 类型 | 必填 | 含义 / 约束 |
|---|---|---|---|---|
| 1 | `id` | string | ✅ | 记录唯一 ID；合成自测记录以 `SYN-` 开头 |
| 2 | `unit` | string | ✅ | 采购 / 招标单位全称 |
| 3 | `project` | string | ✅ | 项目名称，**不含标段** |
| 4 | `lot` | string | — | 标段；无则空串 `""` |
| 5 | `phase` | enum | ✅ | 见 §2 六阶段 |
| 6 | `publish_date` | datetime | ✅ | `YYYY-MM-DD[ HH:MM]` |
| 7 | `source` | string | ✅ | 来源站点名称（中文） |
| 8 | `source_tier` | enum | ✅ | `official` / `aggregator`，见 §3 |
| 9 | `source_url` | string | 条件 | 真实记录必填且非空；合成记录必须为空 |
| 10 | `doc_get_start` | datetime\|null | — | 招标文件获取开始 |
| 11 | `doc_get_end` | datetime\|null | — | 招标文件获取结束；须 ≥ `doc_get_start` |
| 12 | `bid_deadline` | datetime\|null | — | 投标文件递交截止 |
| 13 | `open_time` | datetime\|null | — | 开标时间；通常与 `bid_deadline` 相同 |
| 14 | `budget_raw` | string | — | **金额原文字符串**，保留单位 / 括号 / 占位写法，不数值化 |
| 15 | `project_code` | string | — | 招标 / 项目编号；允许 `*` 掩码值 |
| 16 | `basis_no` | string | — | 依据文号，如 `晋粮储办规[2026]42号` |
| 17 | `contact` | string | — | 联系方式，**必须已掩码** |
| 18 | `parent_id` | string\|null | — | 父公告 ID；更正 / 结果类挂回原公告 |
| 19 | `data_origin` | enum | ✅ | `public_search` / `synthetic` |
| 20 | `verified_on` | date | ✅ | 核验日期 |
| 21 | `synthetic_note` | string | 条件 | 仅 `synthetic` 必填，说明「不代表真实项目」 |
| 22 | `archived` | bool | — | 是否已归档；归档后不再进入时间窗预警 |
| 23 | `notes` | string | — | 核验记录、口径说明、异常备注 |

## 2. `phase` 六阶段与固定顺序

| 序 | 阶段 | 说明 |
|---|---|---|
| 0 | `招标计划` | 项目信息 / 预计发布时间，通常无时间窗 |
| 1 | `招标公告` | 带获取文件窗口、递交截止、开标时间 |
| 2 | `更正公告` | 可覆盖父公告的截止日与开标日 |
| 3 | `中标候选人公示` | 带公示期 |
| 4 | `中标结果` | 项目生命周期终点之一 |
| 5 | `成交结果` | 磋商 / 竞争性磋商的终点 |

顺序用于 `timeline.effective_deadline`：更正公告排在招标公告之后，所以新日期能覆盖旧日期。

## 3. `source_tier` 信任顺序

| 值 | 判定 | 用途 |
|---|---|---|
| `official` | 法定发布平台 / 采购人官方渠道 | 同阶段冲突时的**唯一基准值** |
| `aggregator` | 商业聚合站、转载站、企业信息页 | 只作线索与去重证据，不写入主台账 |

`dedup.canonical()` 先筛 `official`、再按发布时间取最新。**不能只按时间取最新**：本项目里候选人公示的转载页 `20:31` 比官方页 `20:35` 还早，按时间排序会选错。

## 4. 校验规则（`nr/schema.py`）

**Error（验收必须 0）**

- 9 个必填字段缺失或为占位值
- `phase` / `source_tier` / `data_origin` 不在枚举内
- 任一日期字段非空但格式不可解析
- `doc_get_start > doc_get_end`
- 真实记录缺 `source_url`；合成记录缺 `synthetic_note` 或带了 `source_url`
- `contact` 含未掩码手机号 / 邮箱

**Warning（需人工复核，不阻断）**

| warning | 含义 |
|---|---|
| `placeholder_budget` | 原文是 `0.000000 万元（人民币）`、`待定` 这类占位值，禁止当金额 |
| `missing_budget` | 转载页没抄预算（信息不全，但不是陷阱） |
| `missing_deadline` | 招标公告缺递交截止 |
| `missing_doc_window` | 招标公告缺获取文件窗口 |
| `open_before_deadline` | 开标早于递交截止，需回原文确认 |
| `correction_without_parent` | 更正公告没填 `parent_id` |

当前实测：`errors 0 / warnings 10 / needs_review 8`（由 `nr verify` 生成）。

## 5. 占位值判定

`is_placeholder()` 判为占位的写法：

- 空串、`-`、`--`、`null`、`none`、`n/a`、`待定`、`未知`、`暂无`、`无`
- 纯零金额：`0`、`0.000000`、`0.000000 万元`、`0.000000 万元（人民币）`、`￥0.00 元`

注意区分：`6162896.00 元(中标价)` 是真实金额，不是占位；`714.00(万元)` 是项目总投资，不是预算 —— 三者口径不同，所以 `budget_raw` 一律存原文字符串。

## 6. 隐私与掩码约定

- 手机号：`15110622366` → `151****2366`（保留前 3 后 4）
- 邮箱：`zzcxmglzb@163.com` → `***@163.com`（只保留域名）
- 座机（如 `0354-5750273`）不匹配手机号规则，不处理
- `mask_pii()` 幂等，重复调用不会二次破坏
- `nr verify` 的 V05 会扫描全库结构化字段，发现未掩码信息直接 FAIL

公告虽是公开信息，但交付包会被转发、被公开，没必要带着完整个人联系方式。

## 7. 最小示例

```json
{
  "id": "HB337-C-01",
  "unit": "国家粮食和物资储备局湖北局三三七处",
  "project": "一体化物业服务项目",
  "lot": "",
  "phase": "招标公告",
  "publish_date": "2026-11-30 16:16",
  "source": "中国政府采购网",
  "source_tier": "official",
  "source_url": "https://www.ccgp.gov.cn/cggg/zygg/gkzb/202611/t20261130_27782352.htm",
  "doc_get_start": "2026-12-01 08:30",
  "doc_get_end": "2026-12-07 16:30",
  "bid_deadline": "2026-12-23 09:30",
  "open_time": "2026-12-23 09:30",
  "budget_raw": "0.000000 万元（人民币）",
  "project_code": "HBCZ-2603011934-264980",
  "basis_no": "",
  "contact": "黄志平 156****1716 / ***@qq.com",
  "parent_id": null,
  "data_origin": "public_search",
  "verified_on": "2026-12-02",
  "synthetic_note": "",
  "archived": false,
  "notes": "预算字段为原文占位值；公告期限 5 个工作日。"
}
```

## 8. 合成数据约定

`data_origin: "synthetic"` 的记录只用于算法自测（更正归并、缺字段处理），必须：

1. ID 以 `SYN-` 开头；
2. `synthetic_note` 明确写「不代表任何真实项目」；
3. `source_url` 为空；
4. 在看板与所有交付文档中与真实条目分开计数。

当前 3 条：`SYN-D-00`（原公告）、`SYN-D-01`（更正公告）、`SYN-E-00`（缺字段）。
