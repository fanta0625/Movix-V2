# Movix v2 项目上下文

这是新任务的当前状态入口。先读根 `AGENTS.md`，再从[文档索引](DOCUMENTATION_INDEX.md)按任务读取相关章节。本文只保留能力摘要、当前缺口、证据入口和下一步；字段、状态机与实现细节由对应Contract拥有，公共名称以package `__all__`为准。

## 1. 当前产品阶段

Movix是desktop-first、not desktop-only的AI-first专业非线性视频编辑器。AI与手动编辑必须作用于同一份可审计、可撤销、可保存重开的Core Project。完整产品定位与验收见[Product](product/MOVIX_V2_PRODUCT.md)和[Desktop Requirements](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。

当前已有Windows正式桌面入口与有限编辑、预览、导出闭环，仍处于首次正式发布前。局部实现和验收通过不等于完整Timeline、Media、Desktop UI或专业NLE产品完成。

`C5`已退休为阶段标签，不再作为完成门或延期汇总。后续按可独立验收的用户结果与现有owner推进；本摘要不改变Product优先级，也不因文档整理接受新的设计或实现。

## 2. 当前生产边界与能力

| 范围 | 当前能力与关键约束 | 详细来源 |
| --- | --- | --- |
| 工程模型与格式 | 单Project、单Sequence、排他单Timeline graph；`ProgramSettings`拥有edit rate与Canvas。唯一Project reader/writer为v0.4，旧格式runtime与Accept Current Media路线已删除 | [Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.4](formats/PROJECT_JSON_V0_4.md)、[ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md) |
| Editing / history | 每标签`ProjectSession`唯一拥有Project、history、saved baseline、dirty、revision与commit；Timeline与Program Settings共享transaction/history。Move/Trim/Split/Delete与linked原子编辑已接线；正式Qt Quick轨道头已通过唯一Router接通Track Rename、same-kind Reorder以及Track Add/Remove自动化闭环；持久Track Lock/Sync Lock闭环（`Track.locked`/`Track.sync_locked`为v0.4必填布尔，默认`false`/`true`；locked轨对Move/Trim/Split/Delete、linked任一成员及Track Remove结构化拒绝，Rename/Reorder仍允许；Sync Lock当前只持久化并诚实展示，不伪造Insert/ripple；支持多轨伴随投影与解锁）自动化闭环完成，正式 Windows GUI 验收 DEFERRED；物理Windows console人工验收标记DEFERRED | [Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Workspace Lifecycle](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |
| Workspace / entry | 正式入口`movix -> movix.application_entry:main -> movix.ui.qt.application:main -> WorkspaceWindow`；零标签Welcome、多标签隔离、New/Open/Save/Save As、dirty Close与aggregate Exit已接线。唯一`WorkspaceCommandRouter`分发intent；活动Export由Workspace唯一global lease协调 | [Application Entry / Welcome](app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)、[Workspace Architecture](architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md) |
| Program / audio | 共享Program evaluator产生可选video与有序audio contributions。audio-only、独立Audio、linked/unlinked等值及零贡献静音已接Preview/Export；多贡献因mixer尚未实现，在两端最终preflight阻塞，不启动执行I/O | [Program Semantics §26](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Audio Playback](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)、[Sequence Architecture §19](architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md) |
| Media admission | `MediaObservationOwner`唯一拥有物理observation与batch provenance；shared preflight只消费owner-issued证据。正式 Media Import Review、Strict Media Relink Review、独立 Strict Media Replace Review 与 Strict Stream Reselect Review 已接入当前工程标签的唯一 `WorkspaceCommandRouter` / `ProjectSession` transaction；Relink只替换同一Asset的semantic media target并保留全部受支持 Stream、confirmed stream identity 与 expected baseline，Replace在fresh完整证据和二次确认后更新同一Asset target、映射Stream媒体事实与baseline并保留Asset/Stream/binding/Clip identity，Reselect在完整fresh证据中展示当前Core Stream/confirmed selection和候选物理Stream的global index/kind/format ID，只接受用户明确的全部映射与confirmed set，并在所有引用合法且比较结果不是`MediaBaselineChanged`时同事务更新binding/媒体事实；已有baseline发生变化时拒绝Reselect并引导独立Strict Replace，成功Reselect逐值保留原expected baseline（原值为`None`仍为`None`）。左侧正式Media Panel按标签投影只读Asset列表/详情、选中项Recheck、changed状态Replace、所有既有且非checking状态的Reselect入口，并从唯一media thumbnail owner展示fresh、严格绑定、revision-aware的代表缩略图；多视频无独立代表身份、audio-only、offline、changed、unbound、binding mismatch、unsupported与decode failure均使用不同图标/文案占位。这些review与缩略图均不修改Project、history、dirty、revision或baseline直到用户明确二次确认。fresh完整unverified/match可在binding与capability满足时READY；changed/missing/unsupported阻塞。成功后Panel、Preview、Export从fresh Project重建 | [Expected Media Baseline §18-19](media/EXPECTED_MEDIA_BASELINE_V0_1.md)、[Media Probe/Import](media/MEDIA_PROBE_IMPORT_V0_1.md)、[Consumer Preflight](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)、[Workspace Lifecycle](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |
| Timeline renderer | 正式Workspace使用唯一私有`QQuickView + QWidget.createWindowContainer()`，旧QGraphics Timeline已删除。Python owner投影immutable envelope；QML仅消费可见投影，不拥有Project、编辑或媒体真相。linked A/V为单卡，已有selection、同轨move/trim hard-stop、取消及一次提交；跨兼容轨选择move已接线：纵向换轨只作用于pointer primary，linked companion与其余多选成员保留原Track并共享同一精确时间增量，由Core `move_clips` batch primitive与editing `MoveClipsEdit`原子提交一次 | [Timeline Rendering Architecture](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)、[ADR-0007](adr/0007-widgets-shell-qt-quick-timeline-renderer.md) |
| Timeline viewport / Snap | 双轴Widgets scrollbar、zoom/Fit与每标签viewport已接线；Snap为不持久化的每标签开关，仅支持当前同轨body move。目标为可见playhead、其他Clip edge、Sequence start或内容EOS；cancel/stale/tab切换清除反馈 | [Timeline Requirements §7.2](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[Timeline Rendering Architecture](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) |
| Desktop presentation | 唯一Theme/layout owner，当前固定Dark；Settings/Export共享Dock、AI reserved shell、Media Panel与相邻splitter已接线。Media layout使用同一private preference owner的v3记录及既有v2内存迁移；Panel实现按标签只读observation与代表缩略图投影，不代表完整Media/AI产品能力 | [Desktop UI Foundation §20](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) |
| Source Monitor | 正式接入 WorkspaceWindow 路径：Media Panel 双击/回车激活选中的 Asset/confirmed Stream（默认第一条已确认 VideoStream，audio-only 选 confirmed AudioStream）；Upper Splitter 宽窗口（>=1600）并列显示 Source/Program，窄窗口使用命名明确的分段切换条（“源监视器 / 节目监视器”），切换保留状态；真实媒体解码与 PTS 逐帧导航、静音 Scrub、Source In/Out 范围、越界拒绝提示、source end 及阻塞态互锁；通过 `PlaybackExclusionArbiter` 实现 Source/Program 双向互斥播放；每标签隔离与生命周期（切标签立即停声暂停，切回保持暂停，关闭释放资源与注销）；响应 Relink（兼容保留 range）、Replace / Reselect（清除 range）；不修改 Project、history、dirty 或 revision。同一路径已接入 per-tab source patch / track target session 地基：`movix.app.target_patch` 唯一拥有当前标签的 source patch（Video/Audio 分量→显式 target track）与多选 track target，Source Monitor patch 区域提供 video/audio patch 开关与 target 选择，`TE-REQ-021A` 单视频/单音频共同范围默认、多路/无共同范围不猜测、locked/unavailable/stale/ambiguous 结构化阻塞均按 `TE-REQ-019` 与 `TE-REQ-047`反馈；target/patch 为 session-only，不进入 Project JSON/history/dirty/revision，切换标签保留、关闭重开丢弃；尚未接入 Source-to-Timeline（Append/Insert/Overwrite）。 | [Preview Requirements §3、§5–7](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[Timeline Requirements §4、§8、§13](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[Workspace Lifecycle §28](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[ADR-0004](adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md) |
| Qt i18n | 唯一application-private translator；source English，精确`zh_CN`加载catalogue，失败保留English。Widgets/QML静态文本走既有i18n，用户数据和技术标识不翻译；无语言偏好或运行时切换 | [Desktop UI Foundation §20.17](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) |
| Diagnostics | 唯一application-global runtime/redactor/writer，受限View/Details/Copy/Open Folder/Retry、Workspace/Media/Preview/Export/Theme consumer已接线；G2D-G2G与FDL-07有界化已由001G3接受，不再把001G2D作为待开始任务。Windows `movix --debug`共用同一入口；terminal失效按已接受策略强退，普通日志降级不修改Project | [Local Diagnostics Runtime §38](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md)、[Application Entry / Welcome](app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) |

Core是工程内容真相；Qt/PyAV对象不进入Project JSON或editing history，工程时间使用精确Time/FrameRate/TimeRange。完整依赖边由根 `AGENTS.md`拥有。

## 3. 当前验证状态与待验收项

以下是已有记录的摘要，不是本次文档整理重新运行测试或GUI的结果。实际branch、HEAD、dirty/cached diff和提交资格每次从Git核验；阶段状态不代替提交/发布授权。

| 能力 / 记录 | 当前证据范围 | 后续证据边界 |
| --- | --- | --- |
| v0.4-only Media cutover、Windows Application Entry、Workspace/Chrome与Diagnostics | 已登记自动测试及正式Windows入口人工通过；该人工证据只属于历史 v0.4 cutover 与对应入口范围 | 不代表完整Media、Diagnostics、Windows平台矩阵或Linux支持 |
| Formal Media Import / Strict Relink / Strict Replace / Strict Stream Reselect | Editor 当前标签的多文件 Import Review，以及选中 Asset 的候选文件选择、MediaObservationOwner 异步检查、兼容/引用摘要、二次新鲜度确认、唯一 Router/ProjectSession 原子 transaction、history Undo/Redo、dirty/revision、Save/Save As/Close/Reopen 与 stale/cancel/failure protection 已由自动回归覆盖；Strict Replace 还覆盖同路径 changed、不同路径兼容候选、引用合法性矩阵、二次 fresh 检查与Panel/Preview/Export刷新；Strict Stream Reselect 的实现路径与聚焦自动回归覆盖未引用/已引用合法性矩阵、显式全映射、No Audio、已有baseline changed拒绝及Replace引导、原baseline逐值保留（含`None`）、伪造 confirmation 摘要、no-op、Undo/Redo、Save/Reopen、Panel/Preview/Export刷新与关闭/取消迟到结果隔离；本次三类 Strict Media review 正式 Windows console 入口验收见 `test/人工smoke/2026-09-07.md`，当前为 `DEFERRED`，不由历史 v0.4 cutover 人工证据替代 | 不关闭完整Media Panel/Source Monitor；不以 SSH/offscreen 结果替代正式 GUI 证据 |
| 独立音频001S、001S2 | 自动与正式`movix PATH_TO_PROJECT`人工范围已VERIFIED：audio-only、独立Audio、linked/unlinked、静音、多贡献启动前阻塞与恢复 | mixer及完整Audio/Preview/Export仍未完成；人工证据见本文§5所列Git快照的001S登记，早期Architecture中的待验收文字不覆盖该后续证据 |
| Qt Quick C4 / 006D | 单renderer原子切换、旧路线清理、约定GUI与Normal/Debug RHI观察已VERIFIED | 技术backend观察不代表硬件承诺或性能保证；详见[Rendering Architecture](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) |
| 同轨Snap 007B | 自动回归与正式Windows GUI九项清单已通过，包括开关、四类target、反馈、release/Undo/Redo、取消/关闭与无traceback | 不关闭完整`TE-REQ-061–065`/`TE-SC-011`；提交`a5cc6f9`保留该项证据 |
| Media reserved shell 009B | 实现复审与三种窗口尺寸的正式GUI矩阵均已通过 | 仅覆盖原空shell、splitter、偏好恢复与取消/carry-forward；其内的Media Panel只读observation接线另有自动回归，物理Windows GUI为`DEFERRED`，见[Foundation §20.16](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) |
| Qt i18n 009E / 009E1 | 自动复审VERIFIED；真实Windows系统locale为`zh_CN`时，静态中文、动态数据原样及入口稳定性已PASS | 非`zh_CN`真实系统locale的正式GUI仍DEFERRED；不宣称双locale门完成，详见[Foundation §20.17.8](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) |
| Timeline visual convergence 009C4及R/R2/R3/R4 | 自动与正式入口累计人工验收VERIFIED；ruler/tick/lane在Move、Undo/Redo、zoom、scroll、Fit后覆盖最终viewport，horizon仅属presentation | [Foundation §20.18](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)拥有详细行为、测试与人工证据 |
| Project Format错误隐私 | 七类错误的安全文案与typed非fatal路径已有自动和局部人工证据 | 含isolated Debug `reference_error`/`model_invalid`的完整隐私矩阵仍DEFERRED，见[Workspace Lifecycle §27](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |

当前剩余i18n人工项：在本地物理Windows console、真实系统locale为非`zh_CN`时，从正式`movix`及`movix tests/fixtures/media/linked_av_project.movix.json`进入Welcome/Workspace，检查Widgets/QML静态English、用户名称与路径不变、窗口可操作及无traceback。自动English fallback、环境变量模拟locale或offscreen结果不能替代该证据；累计记录继续在Foundation §20.17维护。

既有PySide signal disconnect warnings，以及部分Windows账户的symlink权限或测试临时目录清理提示，按实际测试结果区分失败与环境残余，不泛化为跳过Qt验证的理由。`tools/windows_ssh_ui_regression/`提供有限技术回归，不代替物理console的正式产品验收。

## 4. 后续产品缺口

| 能力方向 | 尚未完成 / 下一具体边界 | Product入口 |
| --- | --- | --- |
| Media / Source | 正式 Media Import Review、Strict Relink、Strict Replace 与 Strict Stream Reselect 以及原子 Project/history/save-reopen 实现路径已接入；聚焦自动回归覆盖 changed baseline 的 Reselect 拒绝、Replace 引导和原 baseline 保留。Media Panel已接入按标签只读observation、详情、选中项Recheck、changed状态Replace、所有既有且非checking状态的Reselect，以及由 `movix.media` 唯一thumbnail owner提供的真实代表缩略图、严格binding/revision与有界内存缓存；Source Monitor 正式 Workspace 布局与运行时接线已完成（Media Panel 双击/回车激活、Upper Splitter 宽并列窄分段切换、真实解码 transport、PlaybackExclusionArbiter 双向互斥、每标签隔离与 Relink/Replace/Reselect 联动）；per-tab source patch / track target session 地基已接入（统一默认解析、显式流选择、Source In/Out 联动、结构化阻塞、多标签隔离、关闭重开清理），但 Append/Insert/Overwrite 仍未接入且不伪造。 | [Media Requirements](product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)：`MA-SC-020/021`、`MA-SC-042–050`；[Preview Requirements](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)：`PM-REQ-001–004/039–050`；[Timeline Requirements §8、§13](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)：`TE-REQ-016/019/021A/046–055`；Desktop `MED-005` / `OPEN-008` |
| Timeline editing | 轨道头Rename/same-kind Reorder与Track Add/Remove自动化闭环完成，正式Windows console人工验收标记DEFERRED；跨兼容轨Move（pointer primary换轨、companion/其余多选保留原轨并共享精确时间增量、Core batch原子校验与一次history entry）自动回归完成，正式物理Windows GUI验收标记DEFERRED；target/patch、marker及Snap的trim/modifier等其余范围；不重复建立已完成的transaction foundation | [Timeline Requirements](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)：`TE-SC-001/007/011`及相应领域条目 |
| Audio / real media | mixer DSP的owner/算法/格式/时延在首个多贡献执行批前决定；Timeline unlink产品入口、真实filmstrip/waveform/decoder/cache artifact待实现 | [Audio Requirements](product/AUDIO_MIXING_REQUIREMENTS_V0_1.md)、[Media Requirements](product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| Preview / Program | Program Monitor P0 监看与 transport 基础已接线：Play/Pause/Resume/Toggle、Sequence edit rate 逐帧导航、连续静音 Scrub 与 release 恢复意图、playing 离散 seek 保持意图、显式 EOS 与当前合法上界停止、Canvas fit/center/black 居中验证、错误态逐帧移动及通过 `PlaybackExclusionArbiter` 实现 Source/Program 双向互斥播放闭环；Program Monitor 编辑后 fresh refresh（`PM-SC-034` accepted/rejected/no-op、playing 恢复/paused 保持、playhead 规范、stale 隔离与每标签唯一 AVPreviewCoordinator 闭环）已接通；不修改 Project/history/dirty/revision。mixer 多音频贡献、TextClip 与 contentless trailing gap 等 Program 缺口仍在 | [Preview Requirements §3、§5–8、§14](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[A/V Preview Contract](app/AV_PREVIEW_COORDINATION_V0_1.md) |
| Export | 外部目标变化保护`EDL-REQ-028`、专业preset/队列/报告、跨重启与正式分发仍未完成 | [Export Requirements](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| AI / Desktop | 真实AI workflow仍为FRONTIER；完整Media/Source、Light主题、语言偏好/运行时切换等不由reserved shell或当前i18n自动完成 | [AI Requirements](product/AI_EDITING_REQUIREMENTS_V0_1.md)、[Desktop UI Foundation](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) |
| 平台 / 性能 / 发布 | Windows为当前主门，Linux统一兼容门、完整PySide6矩阵、混合DPI、多显示器、系统阴影、Snap Layout hover等未覆盖范围保留；真实媒体性能、打包与发布未完成 | [Portability](architecture/MOVIX_V2_PORTABILITY_STRATEGY.md)、[Performance Requirements](product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |

`006N`无障碍延期保持有效，只有用户在UI范围固定后明确重开才恢复该范围，不删除既有普通快捷键或文本/IME安全。旧R档、固定响应阈值及C4 performance campaign已按`006A`撤销，不作为当前门；真实消费者后的性能观察仍需按Product执行。

下一步由用户选择具体能力，按根规则直接推进已有边界内的工作；仅在真实产品结果、owner或长期契约尚未确定时使用战略流程。非`zh_CN`人工项需要相应真实Windows环境，不能据此暂停独立功能开发，也不能关闭双locale或发布门。

## 5. 历史与阅读入口

完整领域导航见[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。旧Document Lifecycle、Command Routing、Project JSON v0.1-v0.3与已完成Plan用于历史调查，不指导当前owner或新任务范围。

本次摘要整理保留既有完成/延期边界；旧批次流水、历史测试数字与分支拓扑可通过 `git log -- docs/PROJECT_CONTEXT.md` 查询，整理前已提交快照为 `6e785a4:docs/PROJECT_CONTEXT.md`。009B、009E、009C4详细证据仍在Desktop UI Foundation对应章节。本入口不再重复保存那些流水。
