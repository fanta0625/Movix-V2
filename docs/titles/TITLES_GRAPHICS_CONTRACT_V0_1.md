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
