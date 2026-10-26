# Project JSON v0.12

状态：**current 唯一持久格式**。writer 只写 `movix.project.v0.12`，reader 只接受该 schema；v0.11 及更早文档被结构化拒绝（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`）。历史形状见 [v0.11](PROJECT_JSON_V0_11.md)，不再被读取（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。

v0.12 = v0.11 + Title/Graphics Track payload。其余字段与 v0.11 完全一致，语义由各自 Contract 拥有。

## 1. 增量：`tracks[].graphics`

v0.11 的每个 Track 文档新增一个必填字段 `graphics`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `graphics` | object 或 null | **必填**。只有 `kind: "graphics"` 的 Track 非 null |

- `kind: "graphics"`（新 Track kind token）的 Track **必须**携带 `graphics` 对象，且 `caption` 为 null、`items` 为空、`muted`/`soloed` 为 false、`audio_level_db` 为 0。
- `kind: "media"` 与 `kind: "caption"` 的 Track 必须写 `"graphics": null`。
- 旧文档缺少 `graphics` 字段即为 `project_format_missing_field`，不提供默认值、迁移或兼容 reader。

`tracks[].kind` 的闭合 token 集合现在是 `media` / `caption` / `graphics`；`video`、`audio`、`subtitle` 仍然被拒绝。

## 2. graphics 文档

`@json
{
  "graphics": {
    "objects": [
      {
        "id": "object-id",
        "kind": "title" | "lower_third" | "graphic",
        "timeline_range": {"start": {"value": 0, "timescale": 25}, "duration": {"value": 50, "timescale": 25}},
        "fade": {
          "fade_in": {"value": 0, "timescale": 1},
          "fade_out": {"value": 0, "timescale": 1}
        },
        "text": null | {"text": "...", "style": {...}},
        "primary": null | {"text": "...", "style": {...}},
        "secondary": null | {"text": "...", "style": {...}},
        "background": null | {shape},
        "shape": null | {shape}
      }
    ]
  }
}
`@

对象文档是**闭合**的：`id`/`kind`/`timeline_range`/`fade`/`text`/`primary`/`secondary`/`background`/`shape` 九个字段必须全部出现，未知字段被拒绝。
`text_animation` 是同一闭合文档内的**可选**增量字段（见 §5.2）：省略即关闭，writer 只在存在时输出。

按 `kind` 的字段矩阵（其余字段必须为 null）：

| kind | 必须非 null | 可以为非 null | 必须为 null |
| --- | --- | --- | --- |
| `title` | `text` | `background` | `primary`、`secondary`、`shape` |
| `lower_third` | `primary` | `secondary`、`background` | `text`、`shape` |
| `graphic` | `shape` | — | `text`、`primary`、`secondary`、`background` |

`objects` 按 `(timeline_range.start, id)` 排序；同轨对象不重叠；`id` 在 Track 与整个 Timeline 内唯一，且不与 Clip / Element / Caption cue 冲突。

## 3. text 块与 style

`@json
{
  "text": "多行\n文本",
  "style": {
    "font": {"family": "Segoe UI", "weight": 400},
    "size_fraction": {"num": 8, "den": 100},
    "color": {"red": 255, "green": 255, "blue": 255, "alpha": 255},
    "alignment": "left" | "center" | "right",
    "line_spacing": {"num": 6, "den": 5},
    "letter_spacing": {"num": 0, "den": 1},
    "outline": {"enabled": false, "width_fraction": {...}, "color": {...}},
    "shadow": {"enabled": false, "offset_x_fraction": {...}, "offset_y_fraction": {...}, "color": {...}},
    "x_fraction": {"num": 1, "den": 2},
    "y_fraction": {"num": 1, "den": 2},
    "max_width_fraction": {"num": 4, "den": 5}
  }
}
`@

有理数字段与 v0.11 一样使用既有的 signed-rational 文档形状。取值范围与不变量见 [Titles / Graphics Contract §2](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)。

## 4. shape 文档

`@json
{
  "shape": "rectangle" | "ellipse" | "solid",
  "x_fraction": {...},
  "y_fraction": {...},
  "width_fraction": {...},
  "height_fraction": {...},
  "color": {"red": 0, "green": 0, "blue": 0, "alpha": 255},
  "opacity": {"num": 1, "den": 1}
}
`@

`solid` 的几何必须精确为 `(0, 0, 1, 1)`。

## 5. 校验与错误

解码在单一 Core 边界内把 `CoreError` 转成 `ProjectFormatError`；缺失 `graphics` 字段、未知 Track kind、未知对象 kind、未知/闭合外字段、非法形状、Fade 超出对象时长、同轨对象重叠、重复 identity 都被结构化拒绝，且不产生部分 Project。

## 5.1 增量：Clip `audio_fade`（可选 additive 字段）

与 `compositing.animation`、effect `active_range`/`mask` 同类，`tracks[].items[]`
（Clip 文档）可以在同一 schema 内携带一个可选的闭合 mapping `audio_fade`：

```json
{
  "audio_fade": {
    "fade_in": {"value": 1, "timescale": 2},
    "fade_out": {"value": 3, "timescale": 4}
  }
}
```

- 省略与 `null` 都表示“无淡变”；writer 只在非 `None` 时输出该字段，因此不含该字段的既有
  v0.12 文档仍是当前合法文档。
- 出现时必须是闭合 mapping（仅 `fade_in`/`fade_out`），两侧是普通 Time 编码的非负精确值，
  且至少一侧为正；未知字段、负值或两侧为 0 被结构化拒绝。
- 该值只允许出现在仍含至少一个 Audio Element 的 Clip 上；无音频的 Clip 带该字段会被 Core
  `invalid_clip_audio_fade` 拒绝。可见时长预算（`fade_in + fade_out <= Clip 时长`）在显式编辑
  命令提交时校验，不进入 codec（结构性 trim 保留原值），语义见
  [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md#clip-头尾淡入淡出2026-10-26-交付)。

## 5.2 增量：graphics object 的 `text_animation`（可选 additive 字段）

与 Clip `audio_fade` 同类，`tracks[].graphics.objects[]` 可以在同一 schema 内携带一个可选的闭合 mapping
`text_animation`：

```json
{
  "text_animation": {
    "preset": "appear" | "fade",
    "duration": {"value": 6, "timescale": 25},
    "easing": "linear" | "ease_in" | "ease_out" | "ease_in_out"
  }
}
```

- 省略或 `null` 都表示“无逐字动画”；writer 只在非 `None` 时输出该字段，因此不含该字段的既有 v0.12 文档
  仍是当前合法文档。
- 只允许出现在 `kind` 为 `title` / `lower_third` 的对象上；`graphic` 对象携带该字段被结构化拒绝。
- `duration` 是普通 Time 编码的精确正值，`> 0` 且 `≤` 对象 `timeline_range.duration`；出现时三个字段必须齐全，
  未知字段、未知 token 与零/负时长被结构化拒绝。
- 语义（分段、时间政策、与对象 Fade 相乘、split/trim 规则）见
  [Titles / Graphics Contract §10](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)。

## 5.3 增量：`compositing.transform.mirror_horizontal`（可选 additive 字段）

含视频 Element 的 Clip 的 `compositing.transform` 闭合 mapping 新增一个布尔字段：

```json
{
  "transform": {
    "position_x": {"numerator": 0, "denominator": 1},
    "position_y": {"numerator": 0, "denominator": 1},
    "scale": {"numerator": 1, "denominator": 1},
    "rotation_degrees_cw": {"numerator": 0, "denominator": 1},
    "mirror_horizontal": false
  }
}
```

- 这是 Clip-owned 的水平镜像开关（`FXK-UC-002`），**不是**负 `scale`，也不是源 metadata
  `VideoStream.display_transform.mirrored_horizontally`。
- writer 对每个含视频 Element 的 Clip 始终输出该字段；reader 接受省略并读为 `false`，与
  “缺失 `effects` 表示空栈”同类，是 canonical 省略默认值，不是兼容 reader、migration 或第二 writer。
- 出现时必须是 JSON boolean；字符串、数字、`null` 或数组被 `ProjectFormatError`
  （`INVALID_FIELD`）拒绝，路径为 `compositing.transform.mirror_horizontal`。
- 语义、求值顺序与编辑入口见
  [Effects / Compositing Contract §3.1/§6.4](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。

## 6. 相关 owner

| 事实 | owner |
| --- | --- |
| 文档整体与 schema token | `movix.core._project_codec` |
| `tracks[]` 与 `graphics` 片段 | `movix.core._timeline_codec` |
| graphics 对象文档 | `movix.core._graphics_codec` |
| 语义快照 | `movix.core._project_snapshot`（`movix.project.v0.12`） |


## 时间线覆盖条区间字段

`tracks[].items[].effects[]` 的闭合 mapping 可选 `active_range`，使用普通
TimeRange 编码（start/duration）；省略表示整 Clip，出现则必须非空且按序列帧
对齐。start 为 Clip-local，可因 trim/split 重基暂时落在可见区间外。
`transitions[]` 可选整数 `offset_frames`，省略表示 0；writer 只在非零时输出。
正值将相对 alignment 的范围右移，Cross Dissolve 必须包含其绑定剪切点；
Fade 必须为 0。具体行为见 [效果契约](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#时间线特效与转场覆盖条)。
