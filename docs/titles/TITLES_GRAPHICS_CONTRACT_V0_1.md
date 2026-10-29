# Titles / Graphics Contract v0.1

状态：**Accepted 实现契约（首次 P1 的 Title / Lower Third / Graphic 图层）**。
上位产品基线：[Titles / Graphics / Captions 需求](../product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md)（TGC-REQ-001–TGC-REQ-088）、[Desktop Editor Requirements](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。渲染边界沿用 [ADR-0012](../adr/0012-caption-text-layout-and-shared-rasterizer.md) 的共享光栅化决定，Caption 部分见 [Caption Contract](../captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)。

本文拥有 Title / Lower Third / Graphic 的**持久模型、Fade 政策、Program 图层语义、共享渲染入口与 Burn-in 可靠性边界**。UI 控件布局、模板、动画和外部资源不在本文范围。

## 1. owner

| 事实 | owner |
| --- | --- |
| 图文对象、样式、背景、Fade 与轨道不重叠不变量 | `movix.core._graphics`（对外 `movix.core`） |
| 持久文档形状 | `movix.core._graphics_codec` + `_timeline_codec`（Project JSON v0.13） |
| 编辑事务与历史 | `movix.editing._edits` 的 Graphics 操作，经统一 `ProjectEditRequest`/transaction |
| 节目可见性与叠放 | `movix.program`（`ProgramGraphicsLayer`） |
| 逐字动画持久参数与校验 | `movix.core._graphics`（`GraphicsTextAnimation`） |
| 逐字动画分段、调度与逐帧 alpha | Rust `movix_native` 的 `caption::paint_text_block`（唯一文字阶段） |
| 内置文字样式预设库 | `movix.app.graphics_presets`（`GRAPHICS_STYLE_PRESETS`） |
| 文字排版、字形光栅化、形状填充与 alpha 合成 | Rust `movix_native`：`caption::paint_text_block`（唯一文字光栅器）+ `graphics::paint_rgb24` |
| 媒体侧纯值入口、字体可靠性、预览替换政策 | `movix.media.graphics_rendering` |
| Burn-in 像素与字体阻塞 | `movix.export._pyav_backend` |

## 2. 持久模型

`movix.core._graphics` 拥有的唯一持久形状：

- `GraphicsTrack(objects)`：一条 `TrackKind.GRAPHICS` 轨道拥有的对象集；按 `(start, id)` 排序，同轨对象不重叠；多条 Graphics 轨可叠放。
- `TitleObject(id, timeline_range, fade, text, background)`：一个多行文字块 + 可选一个静态形状背景。
- `LowerThirdObject(id, timeline_range, fade, primary, secondary, background)`：主文字必填、次文字可为 `None`、背景可选；结构固定，不因次文字为空产生第二种对象。
- `GraphicObject(id, timeline_range, fade, shape)`：只含一个静态形状，无文字。
- `GraphicsTextStyle(font, size_fraction, color, alignment, line_spacing, letter_spacing, outline, shadow, x_fraction, y_fraction, max_width_fraction)`：闭合受控参数集，无富文本、无逐字样式、无内部图层树。
- `GraphicsShapeStyle(shape, x_fraction, y_fraction, width_fraction, height_fraction, color, opacity)`：`rectangle`/`ellipse`/`solid`；`solid` 是整画布纯色背景，几何固定为 `(0,0,1,1)`。
- `GraphicsFade(fade_in, fade_out)`：对象自身的固定 Fade，精确 `Time`；不是 Clip keyframe、transition 或 effect stack 条目。
- `GraphicsTextAnimation(preset, duration, easing)`：Title / Lower Third 对象级的逐字揭示参数（`appear` / `fade`，精确正 `Time`，闭合缓动集）；`None` 表示关闭。`GraphicObject` 无文字，不持有该字段（见 §10）。

不变量（构造期强制，失败即结构化拒绝且零副作用）：

| 规则 | 错误码 / reason |
| --- | --- |
| 文本非空 | `invalid_graphics` / `graphics_text_empty` |
| 文本 ≤ 2048 字符且无控制字符 | `graphics_text_too_long` / `graphics_text_control_character` |
| 字号 ∈ [1/200, 1/5]；行距 ∈ [1/2, 3]；字距 ∈ [-1/4, 1/2] | `invalid_graphics_style` |
| 描边宽 ∈ [0, 1/50]；阴影偏移 ≤ 1/10 | `invalid_graphics_style` |
| 位置 ∈ [0,1]²；形状尺寸 ∈ (1/1000, 1] | `invalid_graphics_shape` / `invalid_graphics_style` |
| `solid` 形状必须整画布 | `invalid_graphics_shape` |
| `fade_in + fade_out ≤ timeline_range.duration` | `graphics_fade_exceeds_duration` |
| `text_animation.duration > 0` 且 `≤ timeline_range.duration` | `graphics_text_animation_zero_duration` / `graphics_text_animation_exceeds_duration` |
| 同轨对象不重叠 | `graphics_overlap` |
| Graphics 轨不持有 Clip/Caption payload，无 audio level / mute / solo | `invalid_track` / `track_type_mismatch` |
| 对象 ID 在 Track 与 Timeline 内唯一，且不与 Clip/Element/Caption cue 冲突 | `duplicate_id` |

编辑期补充：`validate_graphics_objects_against_program` 要求对象边界、**非零** Fade 时长与逐字动画时长都对齐 Sequence edit rate（`frame_misaligned`）。

## 3. Fade 政策（唯一实现）

`movix.core.graphics_fade_alpha(timeline_range, fade, at)`：

```text
不在区间内                           -> 0
fade_in  > 0 且 at - start < fade_in  -> (at - start) / fade_in
fade_out > 0 且 end - at  <= fade_out -> (end - at) / fade_out
其他                                  -> 1
alpha = min(两项) 且截断到 [0, 1]
```

- 首帧 alpha 为 0；末帧取 Fade Out 的最后一帧。
- Preview 与 Export 对同一节目帧必须调用同一函数，不允许任一端自算斜率或忽略 Fade。
- 设置 / 清除 / 重置都是一次完整提交（`SetGraphicsFadeEdit`）；非法总时长在提交前拒绝，不自动缩短。
- trim 后容纳不了 Fade 即结构化拒绝（`graphics_fade_exceeds_duration`），对象保持原值。
- split 落在 Fade 窗口内时以 `invalid_operation` / `graphics_split_inside_fade` 拒绝：固定时长 Fade 无法在两侧同时逐帧复现原结果。可 split 时左对象保留原 identity 与 `fade_in`、右对象取新 identity 与 `fade_out`，对应帧 alpha 与 split 前一致。

## 4. 编辑操作

| 操作 | 语义 |
| --- | --- |
| `AddGraphicsTrackEdit` | 建立 Graphics 轨并写入初始对象集，一个事务 |
| `InsertGraphicsObjectsEdit` | 追加对象；重叠/身份非法即整体拒绝 |
| `SetGraphicsObjectEdit` | 用完整对象值替换文字/样式/背景/时间（不做部分字段写入） |
| `SetGraphicsFadeEdit` | 设置、清除或重置 Fade |
| `SetGraphicsTextAnimationEdit` | 设置或清除对象级逐字动画；Graphic 对象结构化拒绝 |
| `MoveGraphicsObjectEdit` | 改起点保时长，携带内容与 Fade |
| `TrimGraphicsObjectStartEdit` / `TrimGraphicsObjectEndEdit` | 改可见范围；Fade 容量不足即拒绝 |
| `SplitGraphicsObjectEdit` | 合法帧切分，左右 identity 见 §3 |
| `DuplicateGraphicsObjectEdit` | 新 identity，内容/样式/背景/Fade 全部复制 |
| `RemoveGraphicsObjectsEdit` | 删除对象及自有内容，Undo 完整恢复 |

全部操作经唯一 `ProjectEditRequest`/transaction/history：一个合法操作 = 一个 history entry、一次 revision 推进；locked 轨（`track_locked`）、stale、非法值、冲突均零副作用。Graphics Track 的创建/重命名/删除/排序/锁定沿用既有 Track 操作。

## 5. Program 语义

- 只有 `TrackKind.GRAPHICS` 轨产生 `ProgramGraphicsLayer`；图文不伪装成 Clip、Video Clip effect、Caption 或 monitor overlay。
- 每个可见对象一个 layer，按可见 Track 顺序（`track_index` 升序）排序，先画者在下。
- layer 携带对象自身的 `timeline_range`（不裁剪）与完整对象值，使 Fade 斜坡始终相对真实对象边界；`ProgramGraphicsLayer.alpha_at(at)` 返回该帧 alpha。
- 图文与主要 Caption 轨可同时显示；gap 帧、黑场帧与完整覆盖帧解析同一对象集；`EMPTY`/`EOS`/`AFTER_EOS` 不携带图文。
- 有有效图文但没有视频层时，Program 仍产出黑底 canvas + 图文。

## 6. 共享渲染

合成顺序（Preview 与 Export 相同，不允许各自近似）：

```text
1. 视频层：color/effects/transform/opacity/blend/transition 合成
2. Title/Graphics：按 Track 顺序逐个对象绘制（先形状后各自文字块）
3. Caption：按 Caption Contract 叠加在最上
```

- 唯一文字光栅器是 Rust `caption::paint_text_block`（cosmic-text 排版 + swash 字形），Caption 与 Title/Lower Third 共用；`graphics::paint_rgb24` 只负责对象叠放、形状填充与对象 alpha。
- display raster 尺寸 = `round(width_pixels × pixel_aspect_ratio) × height_pixels`；字号 = `round(size_fraction × raster_height)`；行高 = `round(line_spacing × font_size)`；字距按字形簇累加 `letter_spacing × font_size`。
- 字形合成是 straight-alpha source-over，区域写回时一次 round-half-up；相同输入字节确定。
- 形状填充：`rectangle`/`solid` 整块填充，`ellipse` 按归一化椭圆判据逐像素填充（P1 不做抗锯齿边缘）；合成 alpha = `color.alpha × shape.opacity × object alpha`。

## 7. 字体与字形可靠性

- 复用 Caption 的字体发现与字形覆盖观测（`caption_observe_font` / `caption_missing_glyphs`）。
- `movix.media.graphics_font_reliability(paint)` 给出每个文字块的 `available` 与 `missing_glyphs`，不做替换，供可靠 Burn-in 判定。
- `resolve_graphics_fonts_for_preview` 是受限预览替换政策：字体族不可用时改用可完整覆盖文本的已安装字体；字体存在但缺字形时保留原 identity 并逐字符报告。fallback 只属于当前观察，不改 Project / history / dirty / revision。
- 可靠 Burn-in：`_pyav_backend` 渲染前检查每个文字块的 `available` 与 `missing_glyphs`，任一不满足即以 `export_graphics_font_unavailable` 失败，绝不静默换字体或丢字。

## 8. Preview / Export 一致性

- `ExportPlan.graphics_layers` 在启动时冻结；每帧由 `resolve_export_video_frame` 取当帧可见对象集并随 `ExportVideoFrameTarget.graphics_layers` 交付真实 backend，后续编辑不影响 active job。
- Preview 与 Export 使用同一 `movix.media.graphics_rendering` 入口与同一 Rust 实现。
- 失败、取消、stale 与关闭均不修改 Project；Export 复用既有 preflight/cancel/temp file/原子发布/cleanup 政策。

## 9. Workspace 入口、Preview 与 Export 接入状态

已交付：

- 10 个 `CommandId`（`edit.add_graphics_track` … `edit.remove_graphics_objects`）经唯一 `WorkspaceCommandRouter` 分派，payload 由 `movix.app.graphics_commands` 构造；每个合法 intent = 一个 `ProjectEditRequest` = 一个 history entry。
- 正式 Inspector 面板 `movix.ui.qt._graphics_panel._GraphicsPanel`：Graphics Track 创建、Title / Lower Third / Graphic 创建、文字与全部已交付样式/背景/位置参数、Fade、Apply / Cancel / Reset / Delete；草稿仅存在于控件，Cancel 恢复 Project 值，revision 变化重投影。
  提交边界（2026-10-24）：文字、样式、背景是一个组合草稿，只由显式 `Apply` 提交；存在未提交修改时面板显示
  `Unapplied edits`，`Apply`/`Cancel` 的 tooltip 说明作用范围，多行标题中的 Enter 只是换行。同一 revision 与同一对象值的
  普通重投影保留草稿（不抢焦点），对象值或 revision 真实变化才重载并丢弃旧草稿。功能库 `Add title / Add lower third /
  Add graphic` 复用本面板既有添加控件，创建成功后新对象成为 Inspector 当前选中对象。
  监看回显（2026-10-26 交付，2026-10-28 并入唯一 monitor draft owner）：未提交草稿另以只读
  `draft_previewed` 发出，Workspace 把它包成 `movix.app.monitor_draft.MonitorGraphicsDraft`
  并经唯一入口 `AVPreviewCoordinator.set_monitor_draft` 交给 `_ProgramPreviewProjection`，仅在
  `object_id` 与该层 `object_id` 完全一致时替换 Preview demand 中的对象值（见
  [Effects Contract §7.4](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)）。它**不是**第二个草稿
  owner：图形对象草稿仍只存在于控件，回显与 Clip 参数、音频电平草稿共用同一个 live draft 值，
  不进入 Project、history、dirty、revision 或 Export plan，
  Apply/Cancel/对象或 revision 变化/切标签/关闭标签都清除；没有可用 Preview 栈时回显直接丢弃，
  画面保持 accepted 值。真实像素证据：`tests/ui/test_qt_graphics_draft_preview_pixels.py`
  用真实媒体打开正式 Workspace，未 Apply 的填充色改动让 accepted Program 帧由黑变绿、Cancel 回落、
  Apply 后一次事务保持绿色，保存时磁盘文档仍为 accepted 颜色，切对象/切标签都清除回显且零事务。
- Export：`ExportPlan.graphics_layers` 冻结 + `resolve_export_video_frame` 逐帧解析 + 真实 PyAV backend 像素；缺字体/缺字形以 `export_graphics_font_unavailable` 阻塞，显式替换字体后恢复。
- Preview：`ProgramExecutionWindow.graphics_at`、`PreviewRequest.graphics`、`QtPreviewGraphicsPaint` 记录与受限替换政策全部接线。

Preview 像素（已修复）：

- 根因：`real_media._build_qt_frame` 在没有可见 Caption 时用原始解码 payload 构造 accepted `QImage`，把共享 graphics stage 的输出丢弃了。修复后 accepted 栅格按"视频 → Graphics(Track 顺序) → Caption"取合成结果。
- 证据：`tests/ui/test_qt_preview_graphics_pixels.py` 6 个用例全部通过——真实视频上的精确 50% 绿色叠合（逐通道期望值）、对象范围外帧与对照组逐字节相同、重访帧可复现、第二个节目时间的不透明覆盖、Fade 首/中/末帧 ramp、Caption 与 Graphics 共存（字幕带改变而远处像素不变）。

Timeline（已完成，真实手势通过）：

- 实现：`movix.ui.viewmodel.timeline.GraphicsObjectView` 投影；`_timeline_render_projection` 把图文对象并入既有 leaf 矩形通道（`kind` = `graphics_object`）；adapter 的 hit / pointer / edit 请求携带 `kind`，`graphics_object_selected` 信号发布选择；`product_shell._dispatch_graphics_object_edit` 把 body move 映射为 `EDIT_MOVE_GRAPHICS_OBJECT`、双边 trim 映射为 `EDIT_TRIM_GRAPHICS_OBJECT`，经唯一 Router/history。
- 关键根因（已修复）：播放头竖线的命中判定在轨道对象判定之前生效，且只把 Clip 视为"对象"，于是一条起始时间落在播放头 ±5px 内的图文/字幕矩形会被播放头**静默吞掉**，真实点击与拖动永远无法启动。修复后 `_playhead_body_hit_at` 在指针落在任一轨道对象矩形内时让位给该对象。
- 语义修正：图文对象没有源时间窗，trim 允许向内或向外伸缩，只要求结果非空（`graphics_trim_outside_object` 仅在会形成空区间时拒绝）。
- 证据：`tests/ui/test_qt_timeline_graphics_semantic.py` 13 个用例通过——渲染、点击选择与 Inspector 双向同步、body move 精确 5 帧、左 trim 3 帧、右 trim 4 帧、每次释放恰好一个 history entry、Undo/Redo、Save/Reopen、Escape 取消零副作用、locked 轨拒绝、重叠拒绝、Fade 容量不足拒绝、两种 accepted density 下的精确帧映射、Inspector Delete 按钮一个历史事务。

i18n（已完成）：`i18n/movix_zh_CN.ts` 新增 `_GraphicsPanel` 上下文 44 条文案，`lrelease` 重新生成 `src/movix/ui/qt/resources/translations/movix_zh_CN.qm`（1192 finished / 0 unfinished），`tests/ui/test_qt_translation.py` 增加中文断言并通过。

### 功能库拖放放置

文本卡片释放到图文轨时，以序列帧对齐的落点时间创建对象，保留既有锁轨与重叠拒绝规则；
释放到轨道堆栈下方新轨区域时，同时创建图文轨与对象，一次 Undo 必须同时撤销两者。
`AddGraphicsObjectCommandPayload.new_track_name` 缺省为 `None`，继续使用 `InsertGraphicsObjectsEdit`；
提供名称时使用含初始对象的 `AddGraphicsTrackEdit`，不得先提交空轨再另行创建对象。
无新增 Core 类型、Project 格式或 history owner；成功后仍由既有图文选择及 Inspector 路线接管。
回归入口：`tests/app/test_graphics_drop_commands.py`、`tests/ui/test_qt_library_drop_semantic.py`。

非目标保持不变：花字库、模板、动画、外部资源、富文本、字体打包、HDR/广色域。

### UI 创建位置

Inspector 与功能库的显式 Title/Lower Third/Graphic 添加读取当前标签已接受的 Program playhead，保留精确 Time 和现有帧对齐校验；不再固定为 0。拖放添加继续使用解析后的落点时间。选择新对象、重叠/locked/stale 拒绝与单事务 history 规则不变。

## 10. 逐字动画（TGC-UC-002，2026-10-29 交付）

状态：**已交付的 Titles 动画增量**（`TGC-REQ-042` 的后续强约束内部实现，不改变首次 P1 的“无逐字动画”历史边界，也不扩到 Caption）。

### 10.1 持久值与 owner

- `GraphicsTextAnimation(preset, duration, easing)` 由 `movix.core._graphics` 拥有，字段闭合：
  `preset ∈ {appear, fade}`、`easing ∈ {linear, ease_in, ease_out, ease_in_out}`、`duration` 是精确 `Time`。
- 归属：Title / Lower Third 的**对象级**字段 `text_animation`。整个对象共用一套预设、时长与缓动；
  Title 的一段文字、Lower Third 的主/次两段文字各自按本段字素簇数量解析槽位，不因对象有两个文字块而切换两套动画。
  Lower Third 次文字缺失时不影响主文字动画。
- `None` 是唯一“关闭”表达；零时长没有语义，`GraphicsTextAnimation` 构造即拒绝
  （`graphics_text_animation_zero_duration`），不提供隐式默认值。
- `duration` 从对象自身 `timeline_range.start` 起算，并必须 `≤` 对象可见时长；trim 后容纳不下时对象构造拒绝
  （`graphics_text_animation_exceeds_duration`），不静默缩短、拉伸或删除动画。
- `GraphicObject` 不持有该字段；`SetGraphicsTextAnimationEdit` 对 Graphic 返回
  `invalid_operation` / `graphics_text_animation_requires_text`，不提供空操作伪支持。

持久文档见 [Project JSON v0.12 §5.2](../formats/PROJECT_JSON_V0_12.md)（v0.13 只增量 `time_map`）。编辑器入口 `SetGraphicsTextAnimationEdit`
经唯一 `ProjectEditRequest`/transaction：一次设置或清除 = 一个 history entry、一次 revision 推进。

### 10.2 分段与时间政策（唯一实现）

“字”= **Unicode 字素簇**，由共享文字阶段的 cosmic-text 排版结果给出，不按 code unit、code point 或 UTF-16 单元切割：

- 一个 glyph 的 `[start, end)` 簇范围就是它的槽位身份；同一簇展开成多个 glyph（连字、组合音标、ZWJ emoji 序列、
  代理对）共享同一槽位，绝不把组合记号或代理对拆成两次出现。
- 只含空白（空格、制表符、行边界）的簇不占槽位：换行与空格推进排版但不消耗揭示时间，因此不产生“等待空白”。
  若文本没有任何可见簇（不可能通过 Core 非空白校验，但渲染层防御），整块 alpha 恒为 1。
- 设可见槽位数为 `N`，`p = clamp(elapsed / duration, 0, 1)`，`e = ease(p)`：
  - `appear`：槽位 `i` 在 `e · N ≥ i` 时整字出现（`alpha = 1`），否则 `0`；
  - `fade`：槽位 `i` 的 `alpha = clamp(e · N − i, 0, 1)`，即每个字在一个槽位窗口内淡入。
- 缓动只作用于整段进度 `p`：`linear = u`、`ease_in = u²`、`ease_out = 1 − (1 − u)²`、
  `ease_in_out = u < 1/2 ? 2u² : 1 − 2(1 − u)²`。
- 渲染 alpha 与对象自身 Fade **相乘**：`对象 Fade（Core `graphics_fade_alpha`）× 逐字 alpha`。两者是独立因子、
  没有第二个 alpha owner；Fade 只作用于整体可见性，逐字动画只作用于字素槽位。
- 结果对同一输入字节确定；预览与导出对同一节目帧得到同一结果。

### 10.3 求值与消费者

- Core 拥有持久值、闭合 token 集、时长预算与帧对齐；Program 只在 `ProgramGraphicsLayer.reveal_elapsed_at(at)` 给出
  `at − 对象起点`（无动画时为 `None`），不复制缓动或分段算法。
- `movix.media.graphics_rendering` 把 `GraphicsObjectPaint.reveal_elapsed`、预设与缓动编码进唯一
  `NativeGraphicsObject`/`TextBlockSpec`；Rust `caption::paint_text_block` 拥有分段、槽位、缓动与逐帧 alpha。
- Preview 由 `_ProgramPreviewProjection._graphics_request` 携带 `reveal_elapsed`，Export 由
  `_pyav_backend._graphics_paint` 携带同一值；两者都来自同一个 `ProgramGraphicsLayer`，因此不存在“预览自算斜率”。
- Burn-in 字体可靠性规则不变：缺字体/缺字形仍以 `export_graphics_font_unavailable` 阻塞，不因动画而放宽。

### 10.4 与结构编辑、模型变更的关系

- `trim`：起点变化会重基动画起点；终点变化只要容不下 `duration` 即结构化拒绝。
- `split`：落在动画窗口内（`at < start + duration`）以 `invalid_operation` /
  `graphics_split_inside_text_animation` 拒绝，因为两侧无法同时复现原逐帧结果。合法切分时左对象保留动画、
  右对象清除动画（右对象从自己的新起点开始，复制动画会错误重启）。
- `Duplicate`/`Insert`/`SetGraphicsObjectEdit` 按完整对象值传播；文字修改后自然按新文本的簇数重新解析槽位，
  不持久化任何中间分段或像素结果。
- 动画不进入 Clip keyframe、transition、effect stack、Caption 或 Program overlay；它不是第二产品路径。

### 10.5 验证入口

- Core/Codec：`tests/core/test_graphics_model.py`（零时长、超时长、帧对齐、round-trip、Graphic 文档拒绝、字段缺失即关闭）。
- Editing：`tests/editing/test_graphics_edits.py`（设置/清除一次事务与 Undo/Redo、超长拒绝、trim 与 split 政策、duplicate 传播）。
- Program：`tests/program/test_program_graphics.py`（`reveal_elapsed_at` 的帧精确起点与无动画 `None`）。
- 共享渲染像素：`tests/media/test_graphics_rendering.py`（首/中/末帧递进、缓动差异、空白不占槽位、组合音标与 emoji 簇、确定性）。
- 真实 Preview 像素：`tests/ui/test_qt_preview_graphics_pixels.py`（同一真实媒体控件下逐帧揭示像素差递增）。
- 真实 Export 像素：`tests/export/test_graphics_export_backend.py`（同项目有/无动画的逐帧差异与终帧覆盖）。
- 真实 Workspace 控件：`tests/ui/test_qt_graphics_presets_animation_semantic.py`（显式 Apply 一次事务、清除、Undo、Graphic 隐藏入口）。

未覆盖：正式物理 Windows GUI/DPI、严格 present、性能与 HDR/广色域仍按根规则 `DEFERRED`；自定义缓动曲线、
按字逐样式、逐词时间轴与 Caption 逐字动画不在本增量。

## 11. 文字样式预设（TGC-UC-001，2026-10-29 交付）

状态：**已交付的静态样式预设增量**（`TGC-REQ-041` 的后续扩展；不回写首次 P1 为“已支持花字库”）。

### 11.1 资源与 owner

- `movix.app.graphics_presets` 拥有内置预设库：稳定 `preset_id`、i18n 源标签、声明字段与
  `secondary_scale`。预设是纯值，不含 Qt、字体文件、图片或运行期状态。
- 预设只声明既有 Core 样式能力：`font.weight`、`size_fraction`、`color`、`alignment`、`line_spacing`、
  `letter_spacing`、一个 `outline` 与一个 `shadow`。
- 预设**不改变字体族、位置 `x/y_fraction` 与 `max_width_fraction`**：位置是构图而非样式，且沿用当前字体族
  意味着一台机器不会因为预设作者选的字体缺失而突然无法可靠输出。缺字体/缺字形仍走 §7 的既有可靠性路径。
- 预设资源由本项目自行编写（颜色、字重、间距、描边数值），不含第三方字体或素材，可合法分发且跨机器稳定复现；
  自定义预设保存与资源打包不在首批范围。

### 11.2 应用语义

- 浏览卡片零事务：悬停、点击卡片前不修改 Project/history/dirty/revision。
- 应用是一次显式的完整对象替换：`apply_graphics_style_preset(item, preset)` 只改声明字段，保留文字内容、
  对象 identity、`timeline_range`、自身 Fade、背景与 `text_animation`；随后由既有
  `SetGraphicsObjectEdit`（payload `SetGraphicsObjectCommandPayload`）经唯一 Router 提交为**一个** history entry。
- Lower Third 两行同享预设视觉身份：主文字直接使用预设 `size_fraction`，次文字乘以预设 `secondary_scale`
  （截断到 Core 字号范围），保持层级而不是把两行压成同一字号。
- `GraphicObject` 无文字块：入口隐藏，`apply_graphics_style_preset` 也拒绝，不提供静默无操作。
- 面板存在未提交的文字/样式草稿时拒绝应用并提示先 Apply 或 Cancel，避免把用户草稿夹带进预设事务。
- 预设不会生成任何隐藏图片、独立文字对象或第二渲染路径；应用后仍由同一可编辑 `GraphicsTextBlock` 渲染。

### 11.3 入口与并发

- Inspector `_GraphicsPanel` 的 `Style presets` 卡片按 `GRAPHICS_STYLE_PRESETS` 生成，`objectName` 为
  `movix-graphics-preset-<preset_id>`；卡片图是同一共享图形阶段对预设样式的受限预览栅格，不是手绘缩略图。
  卡片按 `size_scale = 2` 放大字号以保持可读，因此它预览的是预设的颜色/描边/阴影/间距/字重与相对字号差异，
  不是对象最终绝对字号；卡片背景是中灰观察底色，不写入 Project。
- 应用失败（锁轨、重叠、stale、revision 变化）沿用既有 Graphics 拒绝反馈，零副作用。
- 预设与逐字动画互不覆盖：预设只触碰样式字段，动画只触碰 `text_animation`。

### 11.4 验证入口

- 库与应用语义：`tests/app/test_graphics_presets.py`（预设合法域、只改声明字段、层级缩放、Graphic 拒绝、
  真实 Router 单事务）。
- 真实 Workspace：`tests/ui/test_qt_graphics_presets_animation_semantic.py`（真实卡片点击、保留文字与时间、
  一次 Undo/Redo、草稿拒绝、Graphic 隐藏入口）。
- 中英文/多行/长文本由上述用例使用中文与多行正文覆盖；真实 Preview/Export 像素由 §10.5 的同一共享阶段用例覆盖
  （预设改的是同一 `GraphicsTextStyle`，不引入第二像素路径）。
- 中文文案：`i18n/movix_zh_CN.ts` 的 `_GraphicsPanel` 新增预设名、动画入口与提示，`lrelease` 重建
  `movix_zh_CN.qm`，`tests/ui/test_qt_translation.py` 断言运行期 catalogue 生效。

未覆盖：自定义预设库/导入导出/资源打包、预设字体族覆盖与第三方字体分发、正式物理 GUI/DPI 验收（`DEFERRED`）。

## 12. 动态贴纸与 Lottie（TGC-UC-003）

状态：**已交付（2026-10-29）**。选型验证门 VERIFIED；Rust 渲染原语、受控校验器与 pyo3 绑定、
`movix.media` 唯一入口、Core 资源/贴纸对象、`Project JSON v0.16`、editing、Program、Preview/Export、
Media Panel 卡片与 Inspector、`MA-UC-002` 卡片试听已全部接线。正式物理 DPI/声音/性能门仍 `DEFERRED`。
候选复核结论：当前 Git 版 `dotlottie-rs`（`v0.1.60`）可实现受控指定帧渲染、与现路线逐字节等价，但因引擎 `file-io`
无法关断与 Git+子模块依赖成本**不采用**，生产路线不变；此前“因 Conan 被拒”的理由只适用于 crates.io alpha.1。
`Project JSON v0.16` 已原子切换（见 [v0.16](../formats/PROJECT_JSON_V0_16.md)）；`movix.core` 公开
`AnimationResource`/`AnimationPlayback`/`AnimationStickerObject`/`animation_source_frame`，`movix.media`
公开三态解析、探测与唯一栅格入口。静态 `GraphicObject` 仍是独立对象，不冒充本能力。

### 12.1 唯一生产渲染器：ThorVG（vendored，静态链接）

| 候选 | 结论 | 实测依据 |
| --- | --- | --- |
| `dotlottie-rs` Git `v0.1.60`（`03cb06ac`，内置 ThorVG 1.1.3 `589bc41`） | **可用，但不采用** | 不再需要 Conan：内置子模块由 `cc` 在现有 MSVC 工具链下静态编译成功（clean release 46.05s），最小特性 `tvg + tvg-cpu` 即可用 `TvgAnimation::set_frame` + `Renderer::{update,draw,sync}` 完成受控指定帧渲染，输出与我方路线**逐字节一致**（20 个文档 × 45 行输出无差异）。不采用的理由是控制边界与依赖成本：ThorVG `file-io` 在非 wasm 目标被**无条件编译进来且无特性可关**（`tvg_picture_load(路径)` 可达，而我方特性集下返回 `NOT_SUPPORTED`），公开面还包含播放器、asset resolver 与路径加载入口；且 crates.io 仍无 `0.1.60`，只能 Git + 子模块 pin |
| `dotlottie-rs` 0.1.0-alpha.1（crates.io） | **拒绝** | 该版本构建期强制调用 Conan（找不到 `conan` 即 panic）。此结论只适用于 alpha.1，**不外推到当前 Git 版本** |
| `thorvg` 0.6.0 安全包装 | **不使用** | `Picture::duplicate()` 会切断 `Animation` 与画布的联动：`set_frame` 后几何不变（0/15/30/45/59 各帧输出同一 checksum）。crate 自述 WIP、API 可能变更 |
| `thorvg-sys` 0.4.0 （vendored ThorVG 1.1.2） | **采用** | 已有 MSVC 工具链 + `cc` 静态编译成功（release 35.6s，无新增外部工具、无 CMake/Conan）；`tvg_paint_ref` + `tvg_canvas_add` 后 `set_frame` 逐帧生效；见 §12.2 |

- 唯一生产路径：`native/movix_native/src/lottie.rs`（已落地，随 §12.9 的 `cargo test` 交付）直接消费
  `thorvg-sys` 的 C API，由我们自己持有极薄的安全封装（引擎生命周期、画布/目标缓冲生命周期、typed 错误）。
  不引入 `thorvg` 安全包装，也不保留第二渲染器或 fallback。该模块在 Python 消费方接线前不出现在任何 Python 公共面。
- **进程模型（实测修正）**：引擎以 `tvg_engine_init(0)` 每进程初始化一次且**不终止**（引擎是进程全局，Preview 与
  Export 都长于单帧）；所有引擎操作由**一个进程内互斥量串行**。ThorVG 1.1.2 **不能**从两个线程同时向两张画布栅格化：
  本模块测试套件并行运行时 10 次中有 2 次 `STATUS_ACCESS_VIOLATION`，单线程连跑 10 次全部正常；独立的 4 线程
  512² 探测在 20 次进程里复现 2 次原生崩溃。ThorVG 1.1.3（`dotlottie-rs` 路线）在 80 次并发进程中没有崩溃，
  但上游 `993a4751` 只给 init/term 加锁并留下 `TODO: TaskScheduler would hinder multithreaded use of ThorVG`，
  **不构成线程安全依据**：互斥量保持现状，帧被排队而不是交错。串行成本可接受：512² 单帧引擎栅格 0.23 ms、
  1080² 约 1.0 ms、1920² 约 3.3 ms（§12.2）。
- ThorVG 以静态库编入 `movix._native`，**不新增运行时 DLL**；构建期新增 `thorvg-sys`（bindgen + `cc`）与
  `serde_json`（仅用于受控校验，不信任其中的浮点元数据），与既有 `ffmpeg-sys-next` 使用同一
  `LIBCLANG_PATH`/MSVC 约定。三者都是 native 扩展的强制运行时依赖，不是 Python `movix.media` 依赖，也不进入 `movix.core`。
  版本、许可与限制已写入 `native/env_manifest.json` 的 `lottie_renderer` 段。许可：ThorVG MIT、`thorvg-sys` MIT、
  `serde_json` MIT/Apache-2.0，与项目 `LGPL-2.1-or-later` 兼容。
- 编译特性固定为 `vendored + lottie`（**不带** `fonts`/`png`/`expressions`/`threads`/`svg`/`video`，也**不带**
  `file-io`）：缺字体、表达式、图片解码与**按路径加载**能力在引擎层即被编译掉——`tvg_picture_load(存在的绝对路径)`
  实测返回 `TVG_RESULT_NOT_SUPPORTED`。这是唯一的引擎级保证；除此之外（§12.2）引擎会静默接受多类不支持特性，
  因此受控子集仍由 `lottie.rs` 的校验器拥有。

### 12.2 实测行为（引擎层探测，2026-10-29）

环境：`win64-msvc`、`rustc/cargo 1.98.1`、VS 2019 BuildTools 14.29、`thorvg-sys 0.4.0+thorvg-1.1.2`、
`ABGR8888S`（straight alpha）。同一批文档也在 `dotlottie-rs v0.1.60`（ThorVG 1.1.3）下重跑，
20 个文档 × 45 行输出的位置/覆盖/整缓冲哈希**逐字节相同**。证据、命令与失败证据见
[选型验收记录](../../tests/manual_smoke/2026-10-29-lottie-renderer-selection.md)。

| 探测 | 结果 |
| --- | --- |
| 指定帧渲染 | 帧 0/15/30/45/59 的图形位置线性推进（`min_x` 0→31） |
| 乱序 seek 与重复帧 | `59→3→59→3`、连续两次同一帧均与顺序渲染逐字节一致；跨进程两次运行输出完全相同。同一帧连续请求返回 `INSUFFICIENT_CONDITION`（引擎“帧未变化”语义），按非致命处理 |
| 分数帧 | 0.5/1.0/1.5 生效（亚帧插值），生产不使用分数帧（见 §12.5） |
| 越界帧 | 60/61 钳制到末帧，不报错 → **循环必须由我方时间映射决定**，不能交给库 |
| 透明与 alpha | 空白区 `[0,0,0,0]`；50% 红底 → `[255,0,0,127]`；50% 绿叠其上 → `[84,170,0,190]`，与独立解析 `(85,170,191)` 一致（straight-alpha source-over） |
| 输出尺寸 | 同一动画按目标尺寸缩放（64→128 时 16px 方块 → 32px） |
| 性能（仅 `update/draw/sync`） | 512² 0.23 ms、1080² 约 1.0 ms、1920² 约 3.3 ms；加载约 0.08–0.10 ms |
| 非法文档 | `tvg_picture_load_data` 返回 `TVG_RESULT_INVALID_ARGUMENT`，`total_frame=0`，可 typed 拒绝 |
| 缺图片/外部资源 | **静默丢层**：`assets[].p` 指向不存在或已存在的文件都加载成功、该层不绘制（无 `png`/`jpg` 解码器）→ 必须由我方校验器拒绝（见 §12.6） |
| 文字层 `ty:5` | 加载成功、文字不绘制（只出底图）→ 静默丢内容，**不是加载期拒绝** |
| 表达式（字符串 `x`） | 加载成功、**整层丢失** → 静默丢层 |
| 效果 `ef` | 加载成功、按无效果绘制 → 静默忽略效果 |
| 时间重映射 `tm` | **引擎忽略**：动画 `tm` 0→2 的 fixture 与无 `tm` 逐字节同输出 → 校验层拒绝（`time_remap`），否则静默错时 |
| 轨道遮罩 `tt` | **引擎忽略**：`tt:1` 实测未应用遮罩、直接覆盖底层 → 校验层拒绝（`track_matte`） |
| 层时间键 `st`/`sr` | **引擎忽略**：`st:30` 与 `sr:2` 的 fixture 与 `st:0`/`sr:1` 逐字节同输出 → 校验层拒绝（`time_offset`/`time_stretch`），否则会静默错时 |
| 音频层（`ty:6`） | 加载成功但不绘制；本增量仍在校验层拒绝，避免暗示贴纸带声音 |
| 预合成嵌套 | 深度 2/4/6 均加载并正确绘制内层内容 → 可用；深度上限仍由我方校验器拥有（§12.6） |
| 修剪路径 / 重复器 / 多边形 | 已用合法 fixture 与独立几何 oracle 验证：修剪 0–50% 只保留左半、重复器按 3 份 +16px 偏移落在 28–35/44–51/60–63、五角星与解析多边形掩码差异 ≤30 px |
| 混合模式 `bm` | **引擎忽略**：`bm:3` 与 normal 绘制相同 → 校验器拒绝 `blend_mode`（§12.6） |
| 渐变 `gf`/`gs` | 已用合法 fixture 验证线性红→蓝端点与中点、单调斜坡、描边 8px 宽度与描边外透明；非法 stop 数/越界 stop/动画渐变/缺 type 均结构化拒绝 |

结论：引擎能满足“只按指定帧出栅格 + 透明 alpha + 确定性 + CPU 无线程渲染”，但**不支持特性判定必须由我方校验器拥有**：
引擎不仅对缺图片资源静默成功，也对文字层、表达式、效果、`tm`、`tt`、`bm` 静默接受并以丢层/丢效果/错时间/错合成
继续出图；它的 `INVALID_ARGUMENT` 既不区分特性，也只覆盖非法文档。第一轮把上述特性记为“加载期拒绝”的表格行是
**非法 JSON fixture 造成的误判**，已更正。

### 12.3 Media owner：受控动画资源

- 动画文件身份与生命周期归 **Media**（沿用 LUT 的内容寻址先例），不伪装成 `Asset`：
  当前 `Asset` 要求至少一个 Video/Audio Stream 与 `ExpectedMediaBaseline`，Lottie 没有 AV 流。
- 新增 Core 受控纯值（`movix.core`，随 v0.16 持久化）：`AnimationResource` = 稳定 `id` +
  展示 `name` + `SemanticMediaTarget`（本地绝对路径）+ `content_sha256`（被引用文件的字节身份）+
  原生 `width`/`height` + `frame_count` + 精确 `frame_rate` + 闭合 `format` token（首版只 `lottie_json`）。
  渲染与去重按 `content_sha256` 判定，同名不同内容不顶替。
- 解析状态三态（与 LUT 同构）：`RESOLVED` / `MISSING`（文件不存在或不可读）/ `CORRUPT`
  （字节 hash 不符、或探测/校验失败）。三态都是**可见的 typed 结果**，Preview 显示明确失败占位、
  Export preflight 阻塞；任何状态都不允许“贴纸消失但仍出片”。
- 首版不提供 relink：缺失时按上述 typed 结果拒绝导出，用户重新导入同一文件（hash 相同）即自动恢复引用。
- `.lottie`（zip 容器）、内嵌图片/字体、外部资源目录、网络 URL 全部拒绝，不因上游支持而扩大首版范围。

### 12.4 节目对象 owner：`TrackKind.GRAPHICS` 的闭合对象 kind

- 动画贴纸是**图文轨拥有的对象**，不是新 Track 类型、不是 Clip、不是 Video Clip effect、
  也不是第二个 Program 图层 owner。理由：它需要精确 Program 区间、自身 Fade、同轨不重叠、
  Timeline 投影、统一 history 与 Inspector——这些已由 `GraphicsTrack`/`GraphicsItem` 唯一拥有。
- 新增闭合对象 `AnimationStickerObject`：`id` + `timeline_range` + `fade`(复用 `GraphicsFade`) +
  `resource_id` + `playback`(见 §12.5) + `x_fraction`/`y_fraction`/`width_fraction`（等比，高度由资源宽高比推导）+
  `opacity`。没有文字、背景、形状、效果或遮罩字段；没有资源内脚本、交互或音频。
- 不变量沿用既有图形规则（`graphics_overlap`、`graphics_fade_exceeds_duration`、`duplicate_id`、
  `validate_graphics_objects_against_program` 的帧对齐），新增：`resource_id` 必须存在且 `RESOLVED`
  （`animation_resource_missing`/`animation_resource_corrupt`）、`width_fraction ∈ (1/1000, 1]`、
  位置 ∈ [0,1]²、`opacity ∈ [0, 1]`（与 `GraphicsShapeStyle.opacity` 同域）、`playback` 各字段在闭合域内（`invalid_graphics_animation`）。
- 编辑操作复用既有 10 类 Graphics 事务语义（一次提交 = 一个 history entry、同值 no-op、锁轨/stale/
  重叠/Fade 容量整条拒绝、Undo/Redo/Save-Reopen 由同一路径覆盖）；创建与参数编辑新增唯一请求
  （创建携带 `resource_id` 与初始区间，参数编辑携带 `playback`/`opacity`/`rect`），**不引入第二 operation family**。
- Timeline 投影复用既有图文 leaf 矩形通道，用新 `kind` token 区分；不新增第二套卡片/选择协议。

### 12.5 时间、速度与循环政策（唯一实现）

Core 单一纯函数（`movix.core`，与 `graphics_fade_alpha` 同层）解析每帧源帧号，Preview 与 Export 共用：

```text
elapsed        = at - timeline_range.start            # 精确 Time
source_frame   = source_start_frame + elapsed × frame_rate × speed   # 精确 Fraction
loop = true    : 取 source_frame 对 frame_count 取模（负数按模回归）
loop = false   : 钳制到 [0, frame_count - 1]
渲染帧号        = floor(source_frame)                  # 不用分数帧，保证两端逐帧一致
对象 alpha     = graphics_fade_alpha(range, fade, at) × opacity
```

- `playback = (speed, loop, source_start_frame)`：`speed` 是精确 `Fraction`，闭合域 `[1/8, 8]`（含两端）；
  `source_start_frame` 为非负整数且 `< frame_count`。
- 循环是**对象级政策**，不是库的自动播放：超过一个循环长度后回到 `source_start_frame` 相位；
  不循环的贴纸在末帧静帧保持到对象区间结束，不冻结为空白。
- 帧率与 Program `edit_rate` 不做重采样对齐：贴纸源帧率与编辑帧率各自独立，按上式逐编辑帧取值。

### 12.6 校验、限额与 typed 拒绝（我方 owner）

在把字节交给 ThorVG **之前**，由 `movix.media` 拥有的一次校验产出 typed 结果：

| 规则（首版） | 拒绝 token |
| --- | --- |
| 文档字节 ≤ 8 MiB | `lottie_resource_too_large` |
| 根 `w`/`h` ∈ [1, 4096]，`fr` ∈ (0, 120]，`op > ip`，`frame_count ≤ 100000` | `lottie_metadata_invalid` |
| 层数 ≤ 512，预合成嵌套深度 ≤ 4 | `lottie_structure_limit` |
| 出现 `assets[].p`/`e:1`（外部或内嵌图片）、`fonts`、文本层 `ty:5`、`x` 表达式、`ef` 效果、`tm` 时间重映射、`tt` 轨道遮罩、`au`/`ty:6` 音频、未识别层/形状类型 | `lottie_feature_unsupported`（携带特性 token） |
| 允许的 `gf`/`gs`/`tm`/`rp`/`sr` 参数不完整或越界：渐变 stop 数组非 4 的倍数/少于 8/超过 256、stop 非单调或超出 [0,1]、颜色分量越界、非 1/2 渐变类型、动画渐变、描边缺 `w`；修剪缺 `s`/`e`/`o` 或 `m` 不在 1..4；重复器缺 `c`/`tr`；多边形缺 `sy`/`pt`/`or`/`os`/`ir`/`is` 或 `sy` 非 1/2 | `lottie_document_invalid` |
| `layers[].st ≠ 0`、`layers[].sr ≠ 1`（引擎实测忽略这两个键） | `lottie_feature_unsupported`（`time_offset`/`time_stretch`） |
| `layers[].bm ≠ 0`（引擎实测忽略混合模式，按 normal 绘制） | `lottie_feature_unsupported`（`blend_mode`）——已实现并由 `cargo test` 覆盖 |
| JSON 非法、加载期 `TVG_RESULT_*` 失败 | `lottie_document_invalid` |

- 拒绝发生在导入/探测与每次渲染前解析资源时，零副作用；**绝不静默丢层**（引擎对缺图片、文字层、表达式、
  `tm`、`tt`、`bm` 的行为均已实测不安全）。
- 渲染侧限额与既有画布限额一致：输出像素尺寸受 `ProgramCanvas` 预算约束，超限按既有
  `media_image_conversion_failed`/画布尺寸拒绝处理，不做截断。

### 12.7 Program 与共享渲染

```text
1. 视频层（既有）
2. Graphics 阶段：按 Track 顺序逐个对象；Title/Graphic 走既有文字/形状阶段，
   AnimationSticker 走 lottie 栅格 + straight-alpha 覆盖（同一阶段、同一层序、同一 alpha）
3. Caption（既有）
```

- Program 只产出解析结果（`resource` 身份、`source_frame`、归一化 `rect`、`opacity`、逐帧 `alpha`），
  不读像素、不打开文件。
- 唯一栅格入口是 `movix.media` 的动画渲染包装（内部调用 Rust `lottie`）；Preview 与 Export 同批消费，
  pixel 期望含独立 oracle（几何位置 + 解析合成），不只比较同一实现两次调用。
- Export 在 plan 构建时冻结资源身份与 `content_sha256`；活动 job 不受后续编辑影响，资源失效按 §12.3 typed 失败。

### 12.8 入口与未决实现项

正式入口（已实现）：

- Inspector「动态贴纸」页（`_AnimationStickerPanel`）：导入/移除资源、真实帧悬停预览、按播放头添加、
  区间/速度/循环/源帧/位置/宽度/不透明度/Fade、Apply/Reset/Delete；一次提交一个事务。资源导入与移除各一个事务。
- 卡片预览由同一 `movix.media` 栅格入口按资源帧率出帧，离开/失焦/切标签停止；不得用静态缩略图冒充。
- `MA-UC-002` 音乐卡片试听：`movix.app.media_audition` 拥有每标签 session-only 目标与接受代次，
  `PlaybackTargetKind.AUDITION` 接入唯一 arbiter；Qt 侧按需打开既有 `QtAudioDeviceAdapter` 边界并在停止/关闭时释放，
  Program/Source 开始即暂停试听。物理音箱输出证据仍 `DEFERRED`。

非目标：`.lottie` 容器、内嵌图片/字体、文本层、表达式/脚本、效果、时间重映射、轨道遮罩、音频、交互、
GPU(WebGPU/GL) 后端、远程拉取、HDR/广色域、贴纸逐参数关键帧。

### 12.9 验证计划（实现期）

- Rust（已交付）：`native/movix_native/src/lottie.rs` 的 26 个 `cargo test` 覆盖精确元数据（含 `29.97` →
  `2997/100`）、逐帧几何推进、乱序 seek 与重复渲染逐字节一致、透明/半透明 alpha 的独立解析 oracle、输出缩放、
  帧与输出越界、非法 JSON、元数据越界、11 类不支持特性 token、外部/内嵌资源与 fonts、单层与循环/过深预合成、
  层数上限、拒绝后引擎仍可渲染，以及单帧成本记录。循环相位与取消的端到端证据属消费者接线批次（Core/Preview 拥有）。
  `bm`（混合模式）拒绝已补齐（§12.6）。合法 `gf`/`gs`、修剪路径、重复器、多边形 fixture 先由 `inspect` 证明 JSON 与参数有效，再用独立像素/几何 oracle 验证；非法参数结构化拒绝。消费者接线批次补充了真实 Preview/Export 像素、三态资源解析、卡片预览与 Inspector 证据。
- 独立 oracle：几何位置与 alpha 用解析计算（不从实现生成期望值）；同一 fixture 跨进程输出逐字节一致。
- Core/codec/editing：v0.16 往返与拒绝矩阵、10 类图形事务、`source_frame` 纯函数边界、Save/Reopen、Undo/Redo。
- 真实像素：真实 Preview `QImage` 与真实 PyAV Export 同 fixture 同帧一致；透明合成叠在真实视频上验证。
- 真实 Workspace：语义 Driver 覆盖导入、卡片预览、添加、参数提交（一次事务）、锁轨/stale 拒绝、zh_CN。
- 资源失效：`MISSING`/`CORRUPT`/hash 变化/尺寸不符的 Preview 占位与 Export 阻塞；限额与取消零副作用。
