# Project JSON v0.18

状态：**Historical / Superseded**。v0.18 由 [v0.19](PROJECT_JSON_V0_19.md)（每个 Asset 的
`validation` 媒体证据等级）取代，当前 reader 拒绝该 schema
（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`，[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。
本文只保留该批次的历史形状。

v0.18 = v0.17 + Project-owned `media_bins`（受控层级素材箱）+ 每个 Asset 的
`media_bin_id` 与 `user_metadata`（display name / notes / tags 覆盖）。**除下述增量外，
字段、顺序、闭合规则与语义与 [v0.17](PROJECT_JSON_V0_17.md) 完全一致**：本文只描述增量。
语义 owner：[素材箱与素材元数据 Contract](../media/MEDIA_BINS_AND_ASSET_METADATA_V0_1.md)。

## 1. 增量：根级 `media_bins`

根映射新增**必填**数组 `media_bins`（按同级展示顺序排列，可为空）。每一项是闭合映射：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 稳定实体身份 |
| `name` | string | 已 trim 的非空名称，≤ 100 字符，无控制字符 |
| `parent_id` | string \| null | 同一文档中的箱身份；根箱为 `null` |

文档只保存树，不保存派生视图：没有 `order` 字段（顺序就是数组顺序）、没有深度、
没有子节点列表、没有“全部/未分类”实体、没有展开或选中范围。

## 2. 增量：Asset 的 `media_bin_id` 与 `user_metadata`

`assets[]` 新增两个**必填**字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `media_bin_id` | string \| null | 目标箱身份；`null` 表示未分类 |
| `user_metadata` | object \| null | 用户覆盖；`null` 表示完全没有覆盖 |

`user_metadata`（闭合，三个键都必填）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `display_name` | string \| null | 已 trim 的非空显示名称，≤ 200 字符 |
| `notes` | string \| null | ≤ 4000 字符，允许换行；纯空白按 `null` 解析 |
| `tags` | string[] | 每项 ≤ 64 字符、不含逗号；按大小写不敏感去重，≤ 32 项 |

`null` 与空字符串不是同一状态：`display_name: null` 表示显示导入的 `name`，
`notes: null` 表示无备注，`tags: []` 表示无标签。

## 3. 语义与不变式

- 箱身份全文档唯一；父箱必须存在；不得成环；`MEDIA_BIN_MAX_DEPTH = 8`（含根层）；
  同级名称按 `casefold` 唯一。任一违反都是 `project_format_invalid_field`
  （Core 侧 `INVALID_MEDIA_BIN`），整份文档拒绝。
- `media_bin_id` 必须指向本文档中的箱；未知箱使整份文档拒绝（`asset_media_bin_missing`）。
- 每个 Asset 至多一个箱；不存在多对多成员表。
- 组织与用户覆盖不是媒体事实：`name`、`uri`、`expected_media_baseline`、
  `confirmed_stream_ids`、`streams` 与 binding 形状不变；Import/Relink/Replace/Stream
  Reselect 不因组织而改变。
- 组织变化不计入 Program 内容摘要（封面帧不会因改名或整理被判过期），但计入
  `movix.project.v0.18` 语义快照，因此保存校验、恢复候选与内容比较仍能看到差异。
- 文档不保存浏览范围、多选、展开状态、搜索/筛选/排序或编辑草稿；这些是 per-tab
  session-only 状态。
- 不存在兼容 reader、双 writer、migration 或 fallback：v0.17 文档整体拒绝。

## 4. 验收

`tests/core/test_media_organization.py`（值/层级/顺序/名称/深度/循环、删除提升、
metadata 约束、v0.18 往返与拒绝矩阵、语义快照与封面摘要边界）、
`tests/editing/test_media_organization_edits.py`（单事务、Undo/Redo、原子提升、保存重开）、
`tests/app/test_media_bins_product.py` 与 `tests/ui/test_qt_media_bins_semantic.py`
（Router 与真实 Workspace 闭环）。
