# Caption Editing、SRT 与交付 Contract v0.1

- 状态：**当前有效**，首次 P1 字幕能力（Caption Track / cue / 统一样式 / 主要轨 / SRT 导入候选 / Burn-in / SRT sidecar / 字体可靠性）。
- 上位来源：[Titles / Graphics / Captions Requirements](../product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md)（`TGC-REQ-089`–`TGC-REQ-160`）、[Project JSON v0.11](../formats/PROJECT_JSON_V0_11.md)、[Effects / Compositing Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、[Color Contract](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)。
- 长期决定：[ADR-0012](../adr/0012-caption-text-layout-and-shared-rasterizer.md)（字幕排版/光栅化依赖与共享渲染边界）、[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)、[ADR-0008](../adr/0008-composite-clip-element-aggregate.md)。
- 本文拥有：Caption Track/cue 的领域不变量、SRT 毫秒↔帧政策、导入候选生命周期、样式参数封闭集、字体可靠性状态、Program/Preview/Export 的字幕语义与错误码。字段形状由 Project JSON v0.11 拥有；公共名称由 package `__all__` 拥有。

## 1. Owner 与依赖边界

| 内容 | 唯一 owner | 说明 |
| --- | --- | --- |
| Caption 领域值对象与不变量 | `movix.core`（`movix/core/_caption.py`） | 语言、样式、cue、非重叠、帧对齐、SRT 毫秒/帧转换 |
| 持久形状 | `movix.core`（`_caption_codec.py` ← `_timeline_codec.py` ← `_project_codec.py`） | 唯一 v0.11 reader/writer，无兼容 reader、无 migration |
| 结构编辑与事务 | `movix.editing`（`AddCaptionTrackEdit` 等 11 类） | 与 Timeline 共享单 operation family 与统一 history |
| 命令 payload、SRT 候选、批量检查 | `movix.app`（`caption_commands.py`、`caption_import.py`、`caption_validation.py`） | Router 是唯一 writer；候选与检查零副作用 |
| 逐帧可见性与冻结窗口 | `movix.program`（`ProgramCaptionLayer`、`ProgramExecutionWindow.caption_at`） | Program 是字幕时间与主要轨可见性的唯一语义入口 |
| 排版/光栅化与字体观察 | `movix.media.caption_rendering` → Rust `caption::paint_rgb24` / `caption_font_families` / `caption_observe_font` / `caption_missing_glyphs` | 唯一文字布局与字形光栅化实现 |
| Burn-in 与 sidecar 交付 | `movix.export`（`caption_delivery.py`、`caption_sidecar.py`、`_pyav_backend.py`） | 复用既有冻结/取消/原子发布边界 |
| Inspector 与交付入口 | `movix.ui.qt`（`_caption_panel.py`、`_caption_import_dialog.py`、`product_shell.py`、`_workspace_export.py`） | 只投影与产生 intent，不拥有文字真相 |

`movix.core` 不依赖 Qt、字体 runtime handle、排版缓存或 PyAV；`movix.program` 不依赖 media/Qt/export。字幕不是 Clip element，不是 Title/Graphic，不是 effect，也不是 monitor overlay。

## 2. Core 模型

`TrackKind` 只有 `MEDIA` 与 `CAPTION`。`CAPTION` Track 不承载 `Clip`，而是承载 `Track.caption: CaptionTrack | None`：

```text
CaptionTrack(language: CaptionLanguage, style: CaptionStyle, cues: tuple[CaptionCue, ...])
CaptionCue(id, text, timeline_range)          # 稳定 identity + 非空文本 + 精确范围
Sequence.main_caption_track_id: EntityId | None
```

不变量（构造即校验，失败抛 `CoreError`）：

1. `CaptionLanguage` 是用户显式给出的 BCP-47 形状标记，规范化大小写但不替换语言；不按文件名、系统 locale、轨道顺序或唯一轨猜测。
2. cue 文本非空、无控制字符（`\n` 除外）、长度 ≤ 2048；`timeline_range` 非空。
3. 同一轨 cue 的 id 唯一，按 `(start, id)` 排序，任意两条不 `overlaps`；不同轨之间互不影响。
4. 每条 cue 的 `start`/`end` 必须与当前 Sequence `edit_rate` 对齐（`validate_caption_cues_against_program`）。
5. `CaptionCue` 提供只读 `start`/`end`/`duration` 投影，工程时间一律 `Time`/`TimeRange`，不使用 float 秒。

`CaptionStyle` 是封闭参数集，没有 per-cue override、富文本、逐字样式或 keyframe：

| 参数 | 形状 | 语义 |
| --- | --- | --- |
| `font` | `CaptionFont(family, weight∈{100..900}, italic)` | 用户可识别的字体身份，不含文件路径或 runtime handle |
| `size_fraction` | Fraction ∈ [1/200, 1/5] | 字号 ÷ Program Canvas 高度 |
| `color` | `CaptionColor(r,g,b,a)` 0..255 | 节目颜色意图内的 8 位 RGBA |
| `alignment` | `left` / `center` / `right` | 布局盒内水平对齐，x 锚点是该对齐边 |
| `outline` | `enabled`、`width_fraction ∈ [0, 1/50]`、`color` | 每个字形一个受控描边 |
| `shadow` | `enabled`、`offset_x/y_fraction` 绝对值 ≤ 1/10、`color` | 一个受控偏移阴影 |
| `background` | `enabled`、`color`、`padding_fraction ∈ [0, 1/10]` | 布局盒背后一个纯色矩形 |
| `position` | `x_fraction`、`y_fraction` ∈ [0, 1] | 画布归一化锚点；y 是文本块垂直中心 |
| `max_width_fraction` | Fraction ∈ [1/10, 1] | 自动换行宽度 ÷ Canvas 宽度 |

## 3. SRT 毫秒 ↔ 帧政策

唯一实现位于 `movix.core._caption`：

- `caption_frame_for_milliseconds(ms, edit_rate)`：精确有理数 `ms × rate / 1000` 按“四舍五入、半帧向上”取最近帧；起点与终点分别换算，若折叠到同一帧则返回零时长候选，不发明一帧。
- `caption_time_for_frame(index, edit_rate)`：`Time.frames(index, edit_rate)`。
- `caption_milliseconds_for_time(time)`：写 sidecar 时对已帧对齐边界取最近毫秒（半向上）。

导入候选必须同时显示原始毫秒与规范帧时间（`FRAME_CONVERSION` 诊断），转换永不静默。工程真相是帧，不是毫秒。

## 4. 持久形状

Project JSON 只有 `movix.project.v0.11`（见 [格式文档](../formats/PROJECT_JSON_V0_11.md)）。`tracks[]` 中 `kind: "caption"` 的轨道携带 `caption: {language, style, cues}`，`sequence.main_caption_track_id` 是主要轨身份；`ElementKind.SUBTITLE`、`TrackKind.SUBTITLE`、`TextClip`/`SubtitleElement` 与 v0.10 及更早 schema 一并删除，无兼容 reader、无 migration、无双 writer（ADR-0006）。语义快照 `create_project_semantic_snapshot` 同样包含 caption payload。

## 5. Editing 事务

11 个 operation family 成员，全部走既有 `ProjectEditRequest`/`ProjectMutationTransaction` 与统一 history：

| operation | 语义 |
| --- | --- |
| `AddCaptionTrackEdit` | 追加一条 Caption Track（含可选初始 cue），**不**隐式设置主要轨 |
| `RemoveCaptionTrackEdit` | 删除轨道并在同一事务内发布主要轨身份结果（清除或改选） |
| `SetMainCaptionTrackEdit` | 设置或显式清除主要轨；`None` 表示“不交付字幕” |
| `SetCaptionLanguageEdit` | 修改语言标记 |
| `SetCaptionStyleEdit` | 整条轨样式一次性替换 |
| `ReplaceCaptionFontEdit` | 批量替换一条或多条轨的字体身份（明确替换入口） |
| `InsertCaptionCuesEdit` | 一次性追加 cue 集合（SRT 提交与手工新增共用） |
| `SetCaptionCueEdit` | 替换单条 cue（文本 + 精确范围） |
| `RemoveCaptionCuesEdit` | 删除明确 cue 集合 |
| `SplitCaptionCueEdit` | 在合法帧边界切分为两条非空 cue（右侧分配新 identity，文本由调用方显式给出） |
| `MergeCaptionCuesEdit` | 合并同轨两条相邻 cue，合并文本由调用方显式给出 |

失败、取消、no-op 与 stale 不产生 history entry、dirty 或 revision 变化；locked Track 的目标先被拒绝。

## 6. SRT 导入候选

`movix.app.caption_import.CaptionImportOwner`（每标签一个，线程后置）拥有隔离候选：

1. 读取与解码：BOM（UTF-8/UTF-16 LE/BE）→ 严格 UTF-8 → 严格 GB18030；全部失败则 `ENCODING_UNSUPPORTED`，不用 U+FFFD 静默替换。文件上限 2 MiB。
2. 解析：换行归一化为 `\n`；序号、时间码、空文本、超长文本、反序、零时长、序号乱序都成为带 `cue_index` 的可操作诊断；解析器是 total 的，不抛异常。
3. 帧转换：逐条记录 `FRAME_CONVERSION`（原始毫秒 + 规范帧）；折叠帧报 `ZERO_DURATION`。
4. 重叠：候选内部重叠（`OVERLAP_CANDIDATE`，带冲突条目）与既有 cue 冲突（`OVERLAP_EXISTING`）都在候选阶段定位，写入前不碰 Project。
5. 修正：`with_cue(index, text=…, start=…, duration=…)` 与 `without_cue(index)` 纯函数返回新候选，并重新评估重叠。
6. 提交门槛：`ready`（有 cue、全部 `is_valid`、无文件级诊断）且 `validate_caption_import_binding` 证明 tab/session/runtime/generation/revision/project/sequence/target 全部匹配且仍 fresh 时，`build_caption_import_request` 才给出**一个** `ProjectEditRequest`（新建轨时 `AddCaptionTrackEdit` + 可选 `SetMainCaptionTrackEdit`）。
7. 迟到结果：`CaptionImportOwner` 只交回与当前 `request_id` 匹配的候选；标签关闭时 `close()` 丢弃未取结果。导入新建轨时语言必须由用户显式给出（`caption_import_language_required`），不写 `und`。

## 7. 字体可靠性

`movix.media.caption_rendering` 提供三种观察，均为只读：

| 观察 | 结果 |
| --- | --- |
| `caption_font_families()` | 已安装字体族（排序元组） |
| `observe_caption_font(font)` | `CaptionFontObservation`：`available`（族是否存在）、`resolved_family`、`matched_weight`、`matched_italic` |
| `caption_missing_glyphs(font, texts)` | 仅用所选 face 时缺失的 code point（空格与换行不计） |
| `resolve_caption_font_for_preview(font, text)` | `CaptionFontResolution`：受限预览可实际使用的字体。族不可用 → 替换为第一个能完整覆盖文本的已安装族（否则第一个已安装族），`substituted=True`；族可用但缺字形 → 保持请求身份、`missing_glyphs` 非空，由共享 stage 逐字回退并报告 |
| `caption_display_raster_size(canvas)` | 共享 stage 接受的唯一栅格尺寸 `round(width_pixels × pixel_aspect_ratio) × height_pixels`；由 `movix.media.canvas_raster.canvas_raster_size` 的同一精确推导给出（与 graphics stage、animation sticker 栅格、共享 compositor 及 Preview 档位共用，最小 1 像素） |

替换策略由 `movix.media` 单一拥有：Preview 不得自建第二套选择规则，Export 不走该路径（缺字体/缺字形直接阻塞）。

规则：

1. 字体缺失与字形缺失是两种状态（`FONT_MISSING` / `GLYPH_MISSING`）；Unicode 未承诺文字系统（RTL、完整复杂塑形、竖排、彩色 Emoji）不承诺支持。
2. 受限预览可以 `CaptionPaint(allow_fallback=True)` 借用系统 fallback，但必须持续显示原字体、临时字体与受影响范围；fallback 不改 Project、不写 history、不清 dirty。
3. `evaluate_caption_burn_in(project)` 是 Burn-in 可靠性的唯一判据：无主要轨 / 空轨 / 字体缺失 / 字形缺失 / 观察不可用都不 ready。Export 在 preflight 用同一判据阻塞（见 §10）。
4. 明确字体替换是 `ReplaceCaptionFontEdit`（一个持久、原子、可撤销事务）；取消、失败、stale 时字体引用与 history 不变。
5. 不承诺字体嵌入、字体打包、授权或商业分发。

## 8. Program 语义

1. `ProgramExecutionWindow` 携带 `captions: tuple[ProgramCaptionLayer, ...]`，只包含**主要轨**在窗口内的 cue；`caption_at(at)` 返回该帧可见的单一 cue（含 `frame_time` 帧对齐时间）。
2. 字幕不参与视频层合成顺序：它固定叠加在合成后的 Program Canvas 之上（见 §9），与 Clip Transform/Opacity/blend/effects/color、Timeline transitions 正交。
3. 没有主要轨、主要轨为空或用户显式清除主要轨时，Program 不产生任何 caption 层，也不创造隐含默认轨。
4. 冻结语义：Export 在启动时把当时的主要轨 cue 冻结进 `ExportPlan.caption_layers`，后续编辑不影响该 job。
5. **Program 画布帧（黑场）**：有效节目范围内某一帧若没有任何视频贡献、但有可见的主要轨 cue，它仍是 Program 帧。`PreviewRequest` 以「零视频层 + caption」表达该帧（`has_video_layers=False`，`presentation_id` 是该 Timeline 身份而非任何 Clip 身份）：共享 compositor 产出该 Canvas 的规范黑底，共享字幕 stage 把 cue 画在其上。不得伪造视频源、绕过媒体 admission、复用旧视频帧或另建 compositor；既无视频层又无 cue 的帧继续是 gap，EOS 与非法范围语义不变。

## 9. 共享渲染边界

唯一实现：Rust `caption::paint_rgb24`（cosmic-text 负责字体发现、UAX#14 换行、shaping 与字形光栅化），由 `movix.media.paint_caption_on_canvas(canvas_rgb24, canvas, paint)` 暴露。

- `caption_rendering` 与 `paint_caption_on_canvas` 是 Preview 与 Export 到达该实现的唯一入口；两条路径不得各做一套布局或光栅化。
- Preview 侧的数据通路：`movix.program.ProgramExecutionWindow.caption_at(at)` → `movix.app._program_preview` 把当时可见的 cue 冻结成 `movix.ui.PreviewCaptionRequest`（track/cue 身份、文本、`CaptionStyle`、精确范围、`fallback_allowed`），有两类消费：
  - 有视频层时，`movix.ui.qt.real_media._build_qt_frame` 在把 Rust executor 输出的 RGB24 Program 帧转换为 `QImage` 之前调用共享字幕 stage；
  - 无视频层但有可见 cue 时，`movix.ui.qt.real_media.build_program_canvas_frame` 用 `compose_program_canvas_layers(canvas, (), caption=…)` 一次产出「规范黑底 + 字幕」，再由 `QtAVPreviewController` 把它交给与解码帧完全相同的 generation/stale 接受路径和 Program scopes 测量路径。
  Qt 不参与排版或光栅化，也不为黑场帧发明任何媒体源。
- 输入是既有的 display-raster RGB24（`round(canvas.width_pixels × pixel_aspect_ratio) × height_pixels`，紧凑排列），输出同尺寸 RGB24 与 `CaptionPaintReport`（`used_fallback`、`missing_glyphs`、`resolved_family`、`layout_width/height`）。
- 合成顺序：背景矩形 → 阴影 → 描边 → 文字，逐像素 alpha-over 到画布。
- 颜色域：字幕颜色是 8 位 RGBA，按 Color Contract 的 SDR/BT.709 Program 意图解释；不建立第二套颜色空间。位置/尺寸是画布归一化 fraction，monitor zoom/fit/DPI/resize 只改变观察。
- 空层优化：无可见 cue 时不进入排版，保证无字幕工程与 gap 帧零额外像素。
- 字体观察不可用时 Preview 仍然显示帧，但 `QtPreviewCaptionPaint.restricted` 为真，面板以一条持久、非阻塞的警告说明具体原因（字体不可用 / 缺字形 / 不允许替换缺失字体 / 画布尺寸不一致 / 绘制失败），并始终点名请求字体、临时字体与受影响轨道；受限帧永不冒充可靠结果。

## 10. Burn-in 与 SRT sidecar

两条路径独立评估、独立报告：

| 能力 | 判据 | 失败表现 |
| --- | --- | --- |
| Burn-in | 主要轨显式选择 + 有 cue + 字体可用 + 字形覆盖完整 | Export preflight 以 `export_caption_font_unavailable` / `export_caption_no_main_track` / `export_caption_no_cues` 阻塞，Project/history/dirty 不变 |
| SRT sidecar | 主要轨显式选择 + 有 cue（只含文本与时间） | `export_caption_no_main_track` / `export_caption_no_cues` / `export_caption_sidecar_unrepresentable` |

- Burn-in 输出画面像素，可编辑真相仍是 Project cue 与 Track 样式；不使用隐藏视频、预渲染 sidecar 或 effect 冒充。
- `format_srt_cues` 输出 UTF-8 canonical SRT（序号 + `HH:MM:SS,mmm` + 文本），不携带任何视觉样式，也不声称携带。
- sidecar 发布复用 Export 的同一目录唯一临时文件、fsync、覆盖观察授权与 `publish_target` 原子替换；取消或失败不留部分文件。
- 视频与 SRT 是**两个独立文件**，不提供跨文件原子保证；一次请求两者时按现有逐文件发布政策处理，部分成功必须如实报告。
- 导出启动冻结主要轨、cue、样式、字体状态与交付选择；之后切轨或编辑 cue 不改变 active job。

## 11. 错误与拒绝原因

| 层 | 稳定标识 |
| --- | --- |
| Core | `INVALID_CAPTION`、`CAPTION_OVERLAP`、`FRAME_MISALIGNED`、`DUPLICATE_ID`、`ENTITY_NOT_FOUND`、`INVALID_TIME`、`TRACK_TYPE_MISMATCH` |
| Core（caption reason） | `invalid_caption_language`、`invalid_caption_font`、`invalid_caption_style`、`invalid_caption_color`、`caption_text_empty`、`caption_text_too_long`、`caption_text_control_character`、`invalid_srt_time`、`invalid_caption_cue` |
| app 候选 | `CaptionImportDiagnosticCode`（14 个封闭 token）+ 提交拒绝 `caption_import_empty_candidate`、`caption_import_candidate_invalid`、`caption_import_target_invalid`、`caption_import_language_required`、`caption_import_language_invalid`、`caption_import_tab_stale`、`caption_import_session_stale`、`caption_import_runtime_stale`、`caption_import_project_stale`、`caption_import_target_stale`、`caption_import_target_invalid` |
| app 检查 | `CaptionCheckCode`：`empty_text`、`non_positive_range`、`frame_misaligned`、`out_of_program_range`、`overlap`、`very_short`、`invalid_text`（只报告，不自动改写） |
| export | `export_caption_font_unavailable`、`export_caption_no_main_track`、`export_caption_no_cues`、`export_caption_sidecar_unrepresentable` |

恢复动作按标识区分，不解析英文消息文本。

## 12. Workspace 与 session-only 状态

- Inspector 的 `_CaptionPanel` 投影当前标签的 Project，草稿只在同一 revision 内保留；选中 cue、导入候选 request id、字体观察结果是 per-tab session-only，不进 Project/history/dirty。
- 字幕列表选择会把 Program 播放头 seek 到该 cue 起点（列表 → Program 的单向可观察同步）。
- **Timeline cue 编辑**：Caption Track lane 内每个 cue 投影为一个矩形（`movix.ui.viewmodel.CaptionCueView` → `_TimelineRenderCaptionCue`，几何由既有 exact `Fraction` 时间↔像素映射得出，QML 只读 envelope、不计算时间）。左键按下即选中（Inspector 列表与 Timeline 共享 `_TabRuntime.caption_selected_cue_id` 这一唯一 session-only 选择值，列表会切到 cue 所属轨并高亮）；拖动 cue 本体为 move（保持时长），拖动左右各 `8` 像素边带为 trim（只改一侧边界），全部按 Sequence edit rate 精确帧对齐，`move` 不允许出现负起点、`trim` 不允许把 cue 压到零时长。
- 每次 move/trim 在释放时最多产生**一个** `_CaptionCueEditRequest`，由 `product_shell` 复核冻结的 tab/session/runtime/generation 与 tab/session/project revision 后，用当前 Project 的 cue 文本组一个 `SetCaptionCueCommandPayload` 交给唯一 `WorkspaceCommandRouter`；重叠、锁轨、stale 或帧不对齐是结构化拒绝，Project/history/dirty/revision 不变且接受的 envelope 仍保留拖动前几何。Escape、切标签、revision 变化与迟到的释放都只取消手势，不派发任何编辑。locked Caption Track 的 cue 仍显示、可选中，但从不 arm 手势。
- 文本草稿与 Project 提交分离：`captionCueText` 是控件草稿，只有“Apply cue”才产生一个事务；控件本地 undo 不进入 Project history。
  同一 revision 与同一 cue 值的普通重投影保留该草稿（不抢焦点），cue 值真实变化（本面板 Apply、Undo、其他表面）或切到另一 cue
  时重载并丢弃旧草稿；存在未提交修改时面板显示 `Unapplied edits`，`Apply cue` 的 tooltip 说明它写入正文与起止帧，
  且字幕正文中的 Enter 只是换行。
- SRT 导入对话框是模态的，因此提交顺序固定为：校验绑定 → 关闭对话框 → 一次性 dispatch（Router 在模态期间阻塞所有命令）。
- 关闭标签会 `close()` 该标签的 `CaptionImportOwner`，迟到结果不能复活。

## 13. 本批覆盖的产品条目

已覆盖并具备自动证据：`TGC-REQ-001`、`004`、`006`、`007`、`008`（Preview 与 Export 共用同一布局与光栅化）、`089`–`160` 中与 Caption 相关的条目。场景证据：`TGC-SC-015`、`016`、`017`、`018`、`019`（move/trim 同时经 Inspector 列表与 Timeline cue 手势、split/merge/delete 经 Inspector，均走统一 history）、`020`、`021`、`022`、`023`、`024`、`025`、`026`、`027`、`028`、`029`、`030`、`031`、`032`、`033`；`TGC-REQ-113`–`116` 的列表/Timeline 双面观察与同步选择由 `tests/ui/test_qt_caption_timeline_semantic.py` 覆盖。

未覆盖：`TGC-REQ-013`–`088`（Title / Lower Third / Graphic / Title Fade）、`TGC-REQ-161`–`168`（AI Caption）、`TGC-SC-001`–`014`、`034`、`035`。本批不宣称整个 Titles / Graphics / Captions PRD 完成。

## 14. 已知剩余缺口

| 缺口 | 影响 | 后续边界 |
| --- | --- | --- |
| Timeline cue 多选与批量操作 | Timeline 上的 move/trim 只作用于单个 cue；多选删除仍在 Inspector 列表 | 独立批次 |
| Timeline cue 的 split/merge/duplicate | 这些结构编辑只在 Inspector 列表提供，Timeline 不做切分/合并/复制手势 | 独立批次 |
| cue 拖动的跨轨移动与吸附 | cue 只能在所属 Caption Track 内移动；手势只做 Sequence edit rate 的精确帧量化，不参与播放头/Clip 边界/marker 的磁吸会话 | 独立批次 |
| 拖动期间的重叠预判 | 拖动中不做同轨重叠预判（幽灵可短暂越过相邻 cue），松手后由 Core 以 `caption_overlap` 结构化拒绝并保持拖动前几何；若产品要求拖动中即时禁止，需要 Core/app 侧候选校验入口 | 独立批次 |
| cue 选择与 Clip 选择独立 | 点选 cue 不清除 Clip 选择，反之亦然（与 marker 选择同构）；未强制单一选择模型 | 独立批次 |
| Inspector 手动切轨不清 Timeline 高亮 | Timeline→Inspector 方向会自动切到 cue 所属轨；反向缺少面板只读信号，用户手动换轨不会清除 `caption_selected_cue_id` | 需要面板新增只读轨切换信号 |
| 垂直滚动的语义级覆盖 | cue 与 lane 共用同一 `viewport.scrollY`，映射结构性同源；现有 fixture 只有 2 条轨、offscreen 视口不激活垂直滚动，故只有纯投影证据 | 多轨 fixture 的语义用例，独立批次 |
| 逐字动画、花字、滚动字幕、其他字幕格式、embedded captions | 未交付，也不显示假入口 | 独立产品决定 |
| 物理窗口/DPI/严格 present/性能 | 自动验收范围外 | `DEFERRED` |
