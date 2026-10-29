# Project JSON v0.16

状态：**current 唯一持久格式**。writer 只写 `movix.project.v0.16`，reader 只接受该 schema；v0.15 及更早文档被结构化拒绝（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`）。历史形状见 [v0.15](PROJECT_JSON_V0_15.md)，不再被读取（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。

v0.16 = v0.15 + Project-owned `animation_resources` + Graphics Track 内的 `animation_sticker` 对象。**除下述增量外，字段、顺序、闭合规则与语义与 [v0.15](PROJECT_JSON_V0_15.md) 完全一致**：本文只描述增量，其余字段的字段级表格以 v0.15 / v0.14 的章节为准。语义 owner：[Titles / Graphics Contract §12](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md#12-动态贴纸与-lottietgc-uc-003)。

## 1. 增量：根 `animation_resources`

根文档新增必填数组 `animation_resources`（无资源时为 `[]`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 稳定的动画资源身份（EntityId） |
| `name` | string | 展示名，1..120 字符，不含控制字符；解析从不信任它 |
| `uri_kind` / `uri` | string | 与 Asset 相同的本地 locator 编码（相对工程路径或绝对路径） |
| `content_sha256` | string | 被引用文件的精确字节身份（64 位小写十六进制，无前缀） |
| `width` / `height` | integer | 组件声明的像素尺寸，1..4096 |
| `frame_count` | integer | 可播放帧数（`op - ip`），1..100000 |
| `frame_rate` | `{numerator, denominator}` | 组件声明的精确帧率，正数且不超过 120 |
| `format` | string | 首版闭合为 `"lottie_json"` |

- 资源身份与生命周期归 Media；`movix.media` 的校验器在字节进入 ThorVG 之前拒绝超限、非法元数据、不支持特性与超结构文档（`lottie_*` typed 失败）。
- 解析是三态：`RESOLVED` / `MISSING` / `CORRUPT`。`CORRUPT` 覆盖 hash 不符、文件被替换、元数据不符或探测失败；Preview 显示 typed 失败、Export 在 plan 构建时阻塞。
- 同一内容身份不因同名不同内容而顶替；不提供 relink，重新导入同一文件（hash 相同）即恢复引用。
- 删除仍被贴纸引用的资源是 `ENTITY_IN_USE` 结构化拒绝。

## 2. 增量：Graphics Track 的 `animation_sticker` 对象

`timeline.tracks[].graphics.objects[]` 的 `kind` 扩展一个闭合值 `"animation_sticker"`。所有对象文档都新增四个字段（非贴纸对象写 `null`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `resource_id` | string \| null | 贴纸引用的 `animation_resources[].id`；非贴纸为 `null` |
| `playback` | object \| null | 贴纸播放政策；非贴纸为 `null` |
| `rect` | object \| null | 贴纸归一化矩形；非贴纸为 `null` |
| `opacity` | rational \| null | 贴纸自身不透明度；非贴纸为 `null` |

`playback` 闭合字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `speed` | `{numerator, denominator}` | 精确速度，闭合域 `[1/8, 8]` |
| `loop` | boolean | 对象级循环政策（不是渲染器自动播放） |
| `source_start_frame` | integer | 非负起始源帧，必须小于资源 `frame_count` |

`rect` 闭合字段（`x`/`y` 是显示栅格的左上角归一化位置）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `x_fraction` | rational | `[0, 1]` |
| `y_fraction` | rational | `[0, 1]` |
| `width_fraction` | rational | `(1/1000, 1]`；高度由资源宽高比与画布比例在渲染时推导 |

- 贴纸对象**不携带** `text` / `primary` / `secondary` / `background` / `shape` / `text_animation`；它们必须为空/省略。非贴纸对象不得携带上述四个贴纸字段。
- 时间、Fade、同轨不重叠、`resource_id` 必须存在、`source_start_frame < frame_count` 都在 Core 校验；边界与 Fade 必须与 Sequence edit rate 对齐。
- 每帧源帧号由 `movix.core.animation_source_frame` 唯一决定（精确 `Fraction`、循环取模或钳制、向下取整），Preview 与 Export 共用。
- 贴纸是 Graphics Track 拥有的对象，**不是** Clip、不是新 TrackKind、不是 Video effect，也不进入 Timeline Clip。

## 3. 与旧格式的差异汇总

- 文档结构差异是根 `animation_resources`、对象四字段与 `animation_sticker` kind；其余形状不变。
- 不存在兼容 reader、migration 或双字段：v0.15 文档被结构化拒绝，`movix.core` 只写 v0.16。
- 语义快照 schema 同步为 `movix.project.v0.16`；资源与对象都参与 dirty/Save/Undo/Redo。

## 4. 验收入口

- 模型、映射、codec 往返与拒绝矩阵：`tests/core/test_animation_sticker.py`。
- 事务/Undo/Redo/锁轨/资源引用：`tests/editing/test_animation_sticker_edits.py`。
- 媒体探测、三态解析、真实栅格：`tests/media/test_animation_resource.py`、`tests/media/test_animation_graphics_stage.py`。
- Program 时间映射与图层：`tests/program/test_program_animation_sticker.py`。
- Export plan 冻结、资源阻塞与真实像素：`tests/export/test_animation_sticker_export.py`。
- 真实 Workspace 导入/真实卡片预览/添加/参数提交/Undo/Redo：`tests/ui/test_qt_animation_sticker_semantic.py`。
