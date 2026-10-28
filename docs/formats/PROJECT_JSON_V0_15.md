# Project JSON v0.15

状态：**current 唯一持久格式**。writer 只写 `movix.project.v0.15`，reader 只接受该 schema；v0.14 及更早文档被结构化拒绝（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`）。历史形状见 [v0.14](PROJECT_JSON_V0_14.md)，不再被读取（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。

v0.15 = v0.14 + Sequence-owned `cover_frame`。**除下述增量外，字段、顺序、闭合规则与语义与 [v0.14](PROJECT_JSON_V0_14.md) 完全一致**：本文只描述增量，其余字段的字段级表格以 v0.14 / [v0.13](PROJECT_JSON_V0_13.md) 的章节为准（形状未变，只有 schema token 变化）。语义 owner：[Export Coordination §9.1](../export/EXPORT_COORDINATION_V0_1.md#91-封面帧选择与管理edl-uc-0012026-10-29-交付)。

## 1. 增量：`sequence.cover_frame`

`sequence` 文档新增一个字段 `cover_frame`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `cover_frame` | object \| null | 封面帧选择；`null` 表示该 Sequence 没有封面 |
| `cover_frame.frame` | `{value, timescale}` | 捕获时的精确 Program 时间，必须是该 Sequence edit rate 的整帧 |
| `cover_frame.image_sha256` | string | 已发布封面图像资源的精确内容身份（PNG 字节的 64 位小写十六进制 `sha256`） |
| `cover_frame.image_width` | integer | 存储图像的精确栅格宽度（1..32768） |
| `cover_frame.image_height` | integer | 存储图像的精确栅格高度（1..32768） |
| `cover_frame.content_digest` | string | 捕获时该工程「节目内容」摘要的 64 位小写十六进制 `sha256`，用于过期判定 |

- **省略该字段**与 `null` 等价（无封面）；出现时五个字段全部必填且闭合，额外字段、缺失字段、非法摘要、非正尺寸都是结构化格式错误。
- `image_sha256` 不是路径、不是文件名；图像本体是 `movix.app.cover_frame.CoverFrameStore` 管理的派生资源（内容寻址），文档只保存可解释的身份与尺寸。资源缺失或内容不一致时显式报告 `UNAVAILABLE`，不换用同名图片、也不静默当作无封面。
- `frame` 在**读取**时只校验 edit-rate 对齐：后续 trim 可以合法地把节目末端移到已存封面之前，此时该选择仍是可解释的历史事实，由 `movix.app` 报告为过期，而不是让文档无法打开。**新捕获**的封面同时要求落在 `[0, EOS]` 闭区间内（`Project.set_cover_frame`）。
- `content_digest` 的计算刻意**排除 `cover_frame` 自身**（`movix.core.create_cover_content_digest`），因此发布或替换封面不会让自己立刻过期；其他任何工程语义变化（Asset、Sequence 设置、整棵 Timeline、输入颜色解释）都会改变该摘要，从而把已存封面标记为过期。
- `cover_frame` 是 Sequence 内容，参与 dirty/Save/Undo/Redo 与语义快照；它**不新增 Clip、不改 Timeline、不延长节目时长**。

```json
{
  "sequence": {
    "id": "sequence-main",
    "name": "Program",
    "timeline_id": "timeline-main",
    "program_settings": {"...": "..."},
    "markers": [],
    "main_media_track_id": "v1",
    "main_caption_track_id": null,
    "color_interpretations": [],
    "cover_frame": {
      "frame": {"value": 12, "timescale": 25},
      "image_sha256": "d72ff312bb7faed402110f22b063973865a31980718b04f9cbc09f62f64c0d6c",
      "image_width": 1920,
      "image_height": 1080,
      "content_digest": "35ce5d2f53fd634b273263022e7c415214f13303b07b7d6a93858a2dad5bcb9a"
    }
  }
}
```

## 2. 与旧格式的差异汇总

- 文档结构差异是 `sequence.cover_frame` 与 schema token；`assets`、`timeline`、其余 `sequence` 字段的形状和语义都不变。
- Clip `effects[].kind` 的合法取值在同批扩展了 `"chroma_key"`（参数闭合为 `key_red`/`key_green`/`key_blue`/`similarity`/`feather`，均为已约分精确有理数且在 `[0,1]`，见 [Effects Contract §3.6/§9.7](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)）；沿用 v0.14 的 `effects` 数组形状、身份与闭合规则，未知 kind 仍是结构化拒绝。
- 不存在兼容 reader、migration 或双字段：v0.14 文档被结构化拒绝，`movix.core` 只写 v0.15。

## 3. 验收入口

- 字段级拒绝矩阵与往返：`tests/core/test_sequence_cover_frame.py`。
- 事务/Undo/Redo/文件不变：`tests/editing/test_sequence_cover_frame_edit.py`。
- 资源发布、校验读取与过期投影：`tests/app/test_cover_frame.py`。
- 正式 Workspace 的捕获/取消/确认/保存/过期/清除：`tests/ui/test_qt_cover_frame_semantic.py`。
