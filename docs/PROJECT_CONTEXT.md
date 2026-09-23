# Movix v2 项目上下文

这是新任务的当前状态入口。先读根 `AGENTS.md`，再从[文档索引](DOCUMENTATION_INDEX.md)按任务读取相关章节。本文只保留能力摘要、当前缺口、证据入口和下一步；字段、状态机与实现细节由对应 Contract 拥有，公共名称以 package `__all__` 为准。

## 1. 当前产品阶段

Movix 是 desktop-first、not desktop-only 的 AI-first 专业非线性视频编辑器。AI 与手动编辑必须作用于同一份可审计、可撤销、可保存重开的 Core Project。完整产品定位与验收见 [Product](product/MOVIX_V2_PRODUCT.md) 和 [Desktop Requirements](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。

当前已有 Windows 正式桌面入口与有限编辑、预览、导出闭环，仍处于首次正式发布前。局部实现和验收通过不等于完整 Timeline、Media、Desktop UI 或专业 NLE 产品完成。

`C5` 已退休为阶段标签，不再作为完成门或延期汇总。后续按可独立验收的用户结果与现有 owner 推进；本摘要不改变 Product 优先级，也不因文档整理接受新的设计或实现。

## 2. 当前生产边界与能力

Core 是唯一工程真相：`Timeline → Track → Clip → 有序 Element`；`TrackKind` 只有 `MEDIA`/`SUBTITLE`；`Clip` 内至多一个 Video Element 与任意个 Audio Element，由 Core `Clip` 构造统一校验。正式持久格式只有 `movix.project.v0.5`，由唯一 reader/writer 读写；v0.4 schema、`MediaClip`/`TextClip`/`AVClipLink`、`av_clip_links`、VIDEO/AUDIO TrackKind 与 `Sequence.main_video_track_id` 已整体删除，不存在第二模型、兼容 reader、migration 或 fallback（[ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md)、[ADR-0008](adr/0008-composite-clip-element-aggregate.md)）。

| 范围 | 当前能力与关键约束 | 详细来源 |
| --- | --- | --- |
| 工程模型与格式 | 单 Project、单 Sequence、排他单 Timeline graph；`ProgramSettings` 拥有 edit rate 与 Canvas。`Project`/`Sequence`/`Timeline`/`Track`/`Clip`/`Element` 是唯一公共图类型；`main_media_track_id` 是唯一持久主 Media 轨身份。Workspace `DOCUMENT_OPEN`/New/Save/Save As、`ProjectSession`/`ProjectStorage` 与 `movix.compiler` Simple Plan 全部走 v0.5；v0.4 文档被结构化拒绝。`create_project_semantic_snapshot`、editing、Program evaluator、`movix.media` Element 取样、Qt Timeline 投影与资源运行时均只消费单模型。 | [Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.5](formats/PROJECT_JSON_V0_5.md)、[ADR-0008](adr/0008-composite-clip-element-aggregate.md) |
| Editing / history | 每标签 `ProjectSession` 唯一拥有 Project、history、saved baseline、dirty、revision 与 commit；Timeline 与 Program Settings 共享 transaction/history；单 operation family（`ProjectEditRequest`/`ProjectMutationTransaction`），不存在 v0.4 或 composite 变体。Move/Trim/Split/Delete/Detach、Ripple/Roll/Slip/Slide、Track Add/Remove/Rename/Reorder/Lock/Sync Lock、Mute/Solo、Sequence marker 与 main Media track 均经统一 history 提交；locked 轨与 stale 结构化拒绝且零副作用。 | [Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Workspace Lifecycle](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |
| 主轨与磁性剪辑 | `Sequence.main_media_track_id` 为唯一持久主 Media 轨身份，`SetMainMediaTrackEdit`/`EDIT_SET_MAIN_TRACK` 经统一 history、Undo/Redo 与 Save/Reopen。`movix.app.magnetic` 提供最近边界 `magnetic_boundary`、`plan_magnetic_delete` 与 `plan_magnetic_move`（主轨压缩 + `sync_locked=True` 轨下游同步位移）；空 Timeline 首个 drop 固定从 0 秒开始并在同一事务建默认 Media 轨与主轨；删除后完整 Timeline 无 Clip 时同事务清空全部空轨与主轨身份。跨轨 Move 由唯一 app planner 与 Core `move_clips`/`MoveClipsEdit` 共享同一 final-state 计划。 | [Timeline Requirements](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) `TE-REQ-095`–`TE-REQ-119`、[人工 smoke](../test/人工smoke/2026-09-15-main-track-magnetic.md) |
| Source patch / placement | `movix.app.target_patch` 唯一拥有当前标签的 source patch / Media track target 与 Q1-A 有序音频多选；session-only，不进入 Project/history/dirty/revision。Append/Insert/Overwrite/Place 四类 command payload 只携带冻结的单一 `PlacementRequest`（`movix.app.placement`），`TimelineEditCoordinator` 只接受该请求；Media Panel drop 只解析一条 MEDIA 目标轨（悬停轨或一次新建单 MEDIA 轨），没有 companion、scalar stream 或双请求分派。`MediaDropPlan` 携带 `track_id` + `request` + `new_tracks`。派生默认 source 窗口在 app 计划中按当前 `edit_rate` 解析到帧网格（`resolved_placement_window`/`align_window_to_edit_rate`）：video 参与的派生窗口 duration 向下取整到最后一个完整 edit frame，起点与显式 Source In/Out 保持精确；ghost、admission 与 commit 消费同一结果。 | [Workspace Lifecycle §28、§29.8](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Timeline Requirements §26](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087) |
| Program / audio | 共享 Program evaluator 产生可选 video 与有序 audio contributions；每个参与 Audio Element 一个贡献，支持 Clip mute、Track mute/solo、多贡献 mixer（headroom-preserving float32 求和、只在最终 `AudioOutputSpec` 饱和）、Subtitle unsupported。Preview/Export 各自提供 `SUPPORTED` evidence。 | [Program Semantics](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Audio Playback](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md) |
| Timeline 渲染与取样 | 正式 Workspace 使用唯一 `QQuickView + QWidget.createWindowContainer()`；Python owner 投影 immutable envelope，QML 只消费可见投影。一张 Clip 一张卡，保留 Element 身份；filmstrip 与 waveform 按 Element 取样，多音频按 `Clip.elements` 稳定顺序分 lane；video-only/audio-only 卡使用全高、video+audio 保留 65/35。Track 显示高度由纯 Python ViewModel 按主轨/视频副轨/audio-only/Subtitle 推导（80/64/56/48）。Move/Trim/Split/Detach/Snap/Ripple/Roll/Slip/Slide/Blade 与逐轨磁性已接线，单 history/Undo/Redo/Save-Reopen；逐轨磁性开关为 session-only，磁性插入复用唯一 app final-state 计划并提供 presentation-only 让位预演。Timeline 标尺单击/拖动与播放头 handle 经 adapter 映射为精确帧对齐时间并接入既有 Program Preview seek/scrub；accepted Program position 经唯一 observation → Command Router interaction → Timeline envelope 链路回投，`TE-REQ-039A` follow 在 playback 推进经过可见编辑画布 `75%` 时启动一段短促、分多步 exact proposal 的水平平滑 pan 回到约 `35%`（手势/模态期间屏蔽的进度在结束时补投；真正失败的 seek 保持稳定位置且不触发 follow），follow-ready 为 per-tab session-only。 | [Rendering Architecture §5.7f](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)、[Filmstrip](media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)、[Waveform §12](media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md) |
| Workspace / entry | 正式入口 `movix → movix.application_entry:main → movix.ui.qt.application:main → WorkspaceWindow`；零标签 Welcome、多标签隔离、New/Open/Save/Save As、dirty Close 与 aggregate Exit 已接线；唯一 `WorkspaceCommandRouter` 分发 intent，活动 Export 由 Workspace 唯一 global lease 协调。 | [Application Entry](app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)、[Workspace Architecture](architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md) |
| Media admission | `MediaObservationOwner` 唯一拥有物理 observation 与 batch provenance；正式 Media Import Review、Strict Relink、Strict Replace、Strict Stream Reselect 与未引用 Asset 移除经同一 Router/`ProjectSession` transaction，成功后才修改 Project/history/dirty/revision；Media Panel 投影只读 observation 与代表缩略图。 | [Expected Media Baseline](media/EXPECTED_MEDIA_BASELINE_V0_1.md)、[Workspace Lifecycle](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |
| Desktop presentation / i18n / Diagnostics | 唯一 Theme/layout owner（当前固定 Dark）；Media Panel 网格卡片与悬停详情；Source Monitor 正式布局与 transport。唯一 application-private translator（source English、`zh_CN` catalogue），Widgets/QML 静态文本走既有 i18n。唯一 application-global Diagnostics runtime，`movix --debug` 共用同一入口。 | [Desktop UI Foundation](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)、[Local Diagnostics](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) |
| Portability / AI relay | 长期方向已确定为本地共享Rust引擎与简化移动操作表面；服务器只中转授权AI请求和不可信候选，不拥有Project/history/Preview/Export。该方向尚未实现：当前Python Core/editing/program与Qt/PyAV仍是唯一生产owner，任何owner迁移必须按语言无关向量和原子cutover删除旧实现，不允许双writer/fallback。 | [Portability](architecture/MOVIX_V2_PORTABILITY_STRATEGY.md)、[ADR-0009](adr/0009-local-rust-engine-and-ai-relay-boundary.md) |

Core 是工程内容真相；Qt/PyAV 对象不进入 Project JSON 或 editing history，工程时间使用精确 `Time`/`FrameRate`/`TimeRange`。完整依赖边由根 `AGENTS.md` 拥有。

## 3. 当前验证状态与待验收项

以下是已记录摘要。实际 branch、HEAD、dirty/cached diff 和提交资格每次从 Git 核验；阶段状态不代替提交/发布授权。

| 能力 / 记录 | 当前证据范围 | 后续证据边界 |
| --- | --- | --- |
| 复合模型 atomic cutover | 自动回归覆盖 Core 单模型、v0.5 codec、editing 单 operation family、Program Element 贡献、app 四类 placement 与 Media drop、Qt 一 Clip 一卡、filmstrip/waveform 多音频 lane、Detach、Undo/Redo、Save/Reopen；旧 linked-card 投影协议（`_TimelineRenderCompanionAudioTrack`、`companion_audio_tracks`、`ClipView.is_linked`/`av_link_id`、companion Track 菜单/指示器、card `linked` 标记与 placement companion 提示）已删除，投影只保留单 Clip 单卡；删除测试的有效行为已逐类核对并补齐 NTSC 精确时间与 Track 编辑原子性回归；`tests/app/test_media_drop_plan.py` 迁移为最终 MEDIA/Clip/Element 语义并全绿；派生默认 source 窗口的 edit-grid 解析（`resolved_placement_window`/`align_window_to_edit_rate`）与不兼容视频帧率 auto-conform（`NEAREST_FRAME`）已有聚焦回归。当前 `python -m pytest`（含 offscreen UI）全绿；精确收集数、warning 与平台条件见验证输出。 | 正式物理 Windows GUI（窗口/声音/DPI/RHI）人工验收 `DEFERRED`；不以 SSH/offscreen 结果替代 |
| v0.4-only Media cutover、Windows Application Entry、Workspace/Chrome 与 Diagnostics | 已登记自动测试及正式 Windows 入口人工通过；该人工证据只属于历史 v0.4 cutover 与对应入口范围 | 不代表完整 Media、Diagnostics、Windows 平台矩阵或 Linux 支持 |
| Formal Media Import / Strict Relink / Strict Replace / Strict Stream Reselect / Asset removal | 实现路径与聚焦自动回归覆盖 fresh 检查、引用合法性矩阵、二次确认、原子 transaction、Undo/Redo、Save/Reopen、stale/cancel/failure protection；正式 Windows console 入口验收 `DEFERRED` | 不关闭完整 Media Panel/Source Monitor；不以 SSH/offscreen 结果替代正式 GUI 证据 |
| 独立音频 001S/001S2 | audio-only、独立 Audio、静音、多贡献阻塞与恢复已自动与正式 `movix PATH_TO_PROJECT` 人工 VERIFIED | 完整 Audio/Preview/Export 与物理声音人工验收未完成，`DEFERRED` |
| Program Preview 视频执行 native 切换（集成中间态） | `movix.media.PreviewVideoSession` 物理 decode 已由 `movix._native` Rust session 承担，正式 Workspace Program Preview 真实消费；同批删除旧 PyAV 视频 session、旧 oracle 与临时入口。`PreviewRequest.source_revision` 来自 per-asset media observation revision，不再取 Project revision；speculative 预取只在 worker 有界私有单槽携带 demand 身份与有效性，只有逐值匹配且仍有效的新权威需求才以新 serial 提升。自动回归覆盖严格 binding、精确 PTS/VFR/B-frame/非零首 PTS、顺序窗口/seek、状态码取消/恢复、latest-wins 与 A→B→A、已完成/在途完成/替换/取消的 speculative 竞态、工程零副作用；真实 native session 覆盖 seek/scan 取消后精确 PTS 恢复与 close 回收，11 条语言无关取帧向量 + `python -m pytest` 全绿。当前分支标记为**集成未完成，不得合并或发布** | 尚缺 §27.1/§27.2 的不可变独立贡献执行窗口与下一真实 consumer 接线（当前 `movix.program` 仍逐请求解释 Program，Rust session 只是单 source 同步游标）；本环境无 Rust toolchain，`cargo test` 与 native 重建未能在本任务执行。正式 Windows 物理 console 的可见画面、声音/A-V sync、present interval、DPI/RHI 与持续资源表现 `DEFERRED`；不从语言选择推断流畅，不以 offscreen 替代 |
| Qt Quick 渲染 / 009C4 视觉收敛 | 单 renderer 原子切换、旧路线清理、约定 GUI、Normal/Debug RHI 观察与视觉收敛已 VERIFIED | 技术 backend 观察不代表硬件承诺或性能保证 |
| Timeline Snap / Trim / Ripple / Roll / Slip / Slide / Split / Blade / Detach / Marker | 聚焦 Core/editing/app 原子测试与真实 Qt 语义驱动覆盖吸附、边界、locked/collision/stale 零副作用、单 history、Undo/Redo、Save/Reopen | 正式 Windows 物理 console 人工验收 `DEFERRED`；不以 offscreen 结果替代 GUI 证据 |
| Timeline 播放头 / Program transport 同步 | 真实 Qt 语义驱动覆盖标尺单击 seek、拖动 continuous scrub、Program paused/playing 下时间码/playhead 一致、`75%`→`35%` 分步平滑 follow、手动 zoom 解除与 seek 重新 arm、手势期间暂停/EOS 的补投、失败/阻塞 seek 保持稳定位置且不 arm、瞬时 pending admission seek、EOS/空/scrub/Esc 零工程副作用；纯 adapter follow 用例覆盖多步单调 proposal、不同 zoom、disarm 与不可表达 proposal。Project/history/dirty/revision/selection 逐次断言不变 | 正式 Windows 物理 console 人工验收 `DEFERRED`；不以 offscreen 结果替代 GUI 证据 |
| Media Panel 网格 / 拖放 / 移除与 Source→Timeline Append/Insert/Overwrite、Record In-Out | app/editing/Qt 自动回归覆盖；正式 Windows 物理 console 人工验收 `DEFERRED` | 不代表外部资源管理器拖文件、跨工程拖放、批量调度或完整三点/四点监控完成 |
| Filmstrip / Waveform | 自动回归覆盖取样、调度、有界 cache、投影与 QML leaf；人工 FAIL／待复验项见对应 smoke | 磁盘级 cache、多声道 (>2)、变速、AI 音频分析与正式性能阈值未完成；正式窗口/DPI/RHI 验收 `DEFERRED` |

当前剩余 i18n 人工项：在本地物理 Windows console、真实系统 locale 为非 `zh_CN` 时，从正式 `movix` 与 `movix tests/fixtures/media/linked_av_project.movix.json` 进入 Welcome/Workspace，检查 Widgets/QML 静态 English、用户名称与路径不变、窗口可操作且无 traceback。自动 English fallback、环境变量模拟 locale 或 offscreen 结果不能替代该证据。

复合 Clip 集成的自动门已通过，用户已授权合入 `main` 并采用后续开发中发现问题即回报、修复的滚动人工验证方式。正式 Windows GUI 与物理声音验收仍为 `DEFERRED`；本次合入不代表完整产品验收或发布资格。

## 4. 后续产品缺口

| 能力方向 | 尚未完成 / 下一具体边界 | Product 入口 |
| --- | --- | --- |
| Timeline editing | 主音频轨、字幕轨正式 Track Add 入口仍未提供；正式物理 Windows GUI 复核 `DEFERRED`。 | [Timeline Requirements](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| Media / Source | 完整 Media 产品（bins/搜索/排序/批量清理/metadata override/hover 播放/proxy）与外部资源管理器拖文件、跨工程拖放未完成。 | [Media Requirements](product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| Preview / Program | 视频物理执行已从 PyAV `PreviewVideoSession` 原子切换到 `movix._native` 本地 Rust session，由正式 Workspace Program Preview 真实消费；同源 lookahead/play-start prefill 只在 worker 有界私有槽，经逐值匹配且仍有效的新权威需求提升后才进入 coordinator/panel。Python `movix.program`（可选视频 + 独立有序 0..N 音频）、`AVPreviewCoordinator` transport、共享音频 mixer 与 Qt 音频设备仍是各自唯一 owner，视频硬切不重选/静音/重启音频时钟。同批删除旧 PyAV 视频 session、旧 oracle 与临时入口，无第二 decoder/fallback。Windows provider 为 BtbN FFmpeg 8.1 LGPL shared + ffmpeg-next 8.1.0（证据见 `native/README.md`）；仍为单一 CPU 呈现路径，未实现硬解/零拷贝、compositor、多视频/Transition/Effect 与 audio prefill。当前分支为**集成未完成，不得合并或发布**：§27.1/§27.2 的独立贡献执行窗口与下一真实 consumer 门尚未建立，物理 present、声音、A-V sync 与持续资源证据 `DEFERRED`。 | [Preview Requirements](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[AV Preview §27](app/AV_PREVIEW_COORDINATION_V0_1.md#27-accepted独立贡献驱动的-program-preview-执行边界) |
| Export | 外部目标变化保护后续、专业 preset/队列/报告、跨重启与正式分发未完成。 | [Export Requirements](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| AI / Desktop | 真实AI workflow仍为FRONTIER；AI relay只生成不可信候选、本地校验/应用的产品边界已锁定但尚无runtime。Light主题、语言偏好/运行时切换不由reserved shell或当前i18n自动完成。 | [AI Requirements](product/AI_EDITING_REQUIREMENTS_V0_1.md) |
| 平台 / 性能 / 发布 | Windows为当前主门；Rust引擎、移动UI与native packaging均尚未实施。Linux兼容门、完整PySide6矩阵、混合DPI、多显示器、真实媒体性能、打包与发布未完成。 | [Portability](architecture/MOVIX_V2_PORTABILITY_STRATEGY.md)、[Performance](product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |

`006N` 无障碍延期保持有效，只有用户在 UI 范围固定后明确重开才恢复该范围。旧 R 档、固定响应阈值及 C4 performance campaign 已按 `006A` 撤销。磁盘级 filmstrip/waveform cache、AI 上下文、多声道 (>2) 与正式性能阈值仍延期。

## 5. 历史与阅读入口

完整领域导航见 [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。v0.1–v0.4 格式、旧 Document Lifecycle、Command Routing 与已完成 Plan 只用于历史调查，不指导当前 owner 或新任务范围。旧批次流水、历史测试数字与分支拓扑可通过 `git log -- docs/PROJECT_CONTEXT.md` 查询。
