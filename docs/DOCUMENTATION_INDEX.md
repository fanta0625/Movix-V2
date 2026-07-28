# Movix v2 文档入口

本文是 Movix v2 的文档地图。它的目标不是重复所有设计细节，而是告诉开发者和 AI 协作者：该读哪份文档、哪些文档是当前事实、哪些文档是历史阶段记录。

## 1. 先读什么

默认只读：

```text
docs/PROJECT_CONTEXT.md
```

只有当任务涉及某个模块时，再读取对应详细文档。

不要每次开发都通读全部 docs。长文档用于固定契约和设计边界，短上下文用于快速恢复当前项目状态。

## 2. 当前核心链路

Movix v2已完成v0.1–v0.8工程/编辑/参考预览基础，v0.9.1–v0.9.4 Core/Project JSON v0.2、媒体探测/导入、关联A/V原子编辑与正式Qt接入，v0.10.1–v0.10.4带声音预览，以及v0.11.1 ExportPlan、v0.11.2 backend和v0.11.3 coordinator/Qt入口。人工验收颜色bugfix新增profile V2并完成自动、真实导出与Windows交互验收。v0.11.3及v0.11全阶段已于2026-07-16最终完成；最终自动测试基线为705 passed、0 skipped，PySide6、PyAV、libx264、h264_mf和真实audio-device测试均实际执行：

```text
Simple Plan JSON
        ↓
Timeline Compiler
        ↓
Timeline Core Project
        ↓
Project JSON 保存 / 加载

Local Path -> movix.media -> immutable MediaProbe -> bound Core Asset

ExportPlan + explicit encoding profile
        -> ResolvedEncodingSpec
        -> capability accept/reject
        -> ExportCoordinator one bounded worker
        -> Qt pure state/progress
        -> verified temporary MP4
        -> atomic publication
```

当前编辑与刷新链路：

```text
UI Intent
        ↓
movix.app
        ↓
movix.editing
        ↓
Timeline Core Project
        ↓
TimelineViewModel
        ↓
Qt Scene
```

当前最小编辑、v0.10正式transport与v0.11历史最小桌面导出闭环均已完成。v0.12的D2b2d3已完成，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称；既有私有Product Shell、semantic theme与Product Menu/Toolbar foundation已实现，E2b2d2c3e1最小Canvas / Export composition boundary契约、E2b2d2c3e2a/e2b Canvas state/private adapter/runtime binding及E2b2d2c3e2c2 Product Canvas / ExportPanel action adapter已完成。Panel adapter仍未进入产品composition，唯一50 ms observation pump仍未实现，产品路径未实例化legacy `QtExportController`；当前全量自动测试为2196 passed、0 skipped，`movix.ui.qt.__all__`为20项唯一名称，E、v0.12.2与v0.12仍未完成，尚未进入或完成v0.12.3。当前没有真实product composition或正式产品入口，人工产品验收延期至首次真实Product composition入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险。

第一代P0/P1详细产品需求阶段已经收口：R1a～R1k、Commands / Keyboard / Accessibility与Recovery / Diagnostics详细产品需求基线均已通过战略审核。Interchange / Extensibility只建立了未来P2详细产品需求可评审稿，尚不是正式基线；`IEX-REQ-*`、`IEX-SC-*`与12项`IEX-DEC-CAND-*`都只是评审材料，候选均未选择，`OPEN-041`仍是唯一待决稳定决定，正式进入P2规划前不再推进。

Release / Packaging / Platform Support继续按`DOC-010`、`REL-001`、`REL-002`保持P2 / DEFERRED，不建立详细需求，也不制作正式installer、自动升级、签名、SBOM、发行审批、系统文件关联或正式分发注册，不承诺正式Windows/Linux/macOS支持矩阵。Account / Cloud Project / Sync、Collaboration与Mobile继续按`REL-003`、`REL-004`、`REL-005`延期，不建立详细需求。稳定决定为84项、已锁定83项、待决1项，待决集合仅为`OPEN-041`；R0 Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 116 / 0 / 6`，无行级OPEN。产品负责人已选择路线 B，不再继续旧 v0.12 单活动工程 composition；Workspace / per-tab composition Architecture、ADR-0003与Workspace Lifecycle / Command Delegation目标Contract均已于2026-07-27战略审核接受，复用的是已验证语义与测试向量而非现有类，per-tab Runtime稳定存在而物理QWidget常驻仅是首版策略。Sequence / Program Architecture、ADR-0004及子批次1的Sequence / Program Model与Project-level Unified History两份Contract均已于2026-07-27经战略总对话审核接受；Architecture、ADR、Contract及既有审核结论都不会自动授权后续实现。Model M1 + History H1窄批次已由REVIEW-MH-003通过战略审核，M2私有实现已由REVIEW-M2-001通过战略审核，M3私有settings mutation adapter已由REVIEW-M3-001于2026-07-28通过战略审核。M3只在未发布candidate中绑定exact Project/Sequence/graph identity与调用方声明的before ProgramSettings，原子替换完整settings；Canvas-only替换保持Sequence、graph identity与Timeline领域内容，rate替换同步Timeline兼容投影并保持既有Time/TimeRange精确值，返回前执行完整Model与Core校验。M1–M3不是公共API、持久化或产品能力。H2私有candidate transaction engine已由REVIEW-H2-001于2026-07-28通过战略审核；通过范围仅包括私有`prepare_project_execute/undo/redo`、exact correlation、application order与canonical representation分离、undo逆序、Timeline link/Clip依赖顺序、ProgramSettings通过M3 adapter、完整隔离`next_candidate/next_history/next_project_revision`以及typed stale/conflict/no-op/Core failure。M1–M3/H1/H2历史聚焦124 passed、全量2320 passed且0 skipped。

AUTH-H3-001范围内的私有per-tab Project Session test seam已由REVIEW-H3-002于2026-07-28通过战略审核；接受范围为私有owner、单一published state、H2 prepare组合、两阶段exact commit/Save guard、锁外隔离与immutable snapshot、锁内final guard/single-use/原子state替换、post-commit observer、完整snapshot/baseline/dirty、内存Save/Reopen及alias/multi-session隔离。REVIEW-H3-001是修复前的`Changes Required`，门禁顺序故障注入修复后才由REVIEW-H3-002最终接受。M1–M3/H1–H3聚焦175 passed，Core+editing 471 passed，Project JSON+Compiler 23 passed，全量2371 passed且0 skipped；公共API保持40/21/105且唯一。`DEC-PROJECT-EDIT-001`已撤回无提交的`AUTH-H4-001`：不建设Timeline compatibility adapter、H3-backed双路线或兼容history projection，改为原生Project编辑API、真实调用方直接迁移及迁移后删除旧`TimelineEditSession`/`EditHistory`。AUTH-NPE-D1-001已于2026-07-29形成原生API/依赖/调用方/删除设计，REVIEW-NPE-D1-001要求的契约返修已由REVIEW-NPE-D1-002接受；下一战略门是是否单独授权NPE-I1 private native foundation。该接受不授权Project JSON Migration、调用方迁移、真实Save/Open、Workspace、Compiler、Program Semantic Evaluation、Runtime、Monitoring、Qt及产品接线；`OPEN-041`保持唯一待决决定。

## 3. 文档列表

| 文档 | 状态 | 什么时候读 |
| --- | --- | --- |
| `PROJECT_CONTEXT.md` | 当前上下文入口 | 每次开始新任务前优先读 |
| `product/MOVIX_V2_PRODUCT.md` | 当前 desktop-first、not desktop-only 的 AI-first 专业 NLE 产品定位；v0.9–v0.12 仅保留为历史/当前实施包络 | 讨论专业目标用户、AI 与手动双向编辑、第一代专业闭环、长期能力方向和历史阶段边界时读 |
| `product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md` | 第一代桌面编辑器总需求矩阵；当前已审核产品需求基线 | 讨论第一代与长期专业能力、多工程标签隔离、P0/P1/P2/OUT、LOCKED/OPEN/DEFERRED、AI/手动双向验收或后续专业领域需求边界时读 |
| `product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md` | 当前已审核 Workspace / Project 详细产品需求基线；2026-07-24 通过战略审核 | 讨论多工程标签、前台命令作用域、持久化分类、关闭/退出、任务隔离、恢复边界、单一当前节目和 11 项稳定产品决定时读 |
| `product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md` | 详细产品需求基线已于2026-07-24通过战略审核，13项Media产品决策保持锁定；2026-07-27已澄清`OPEN-053`接受当前媒体进入`OPEN-054`统一Project history，不新增决定或改变统计；R0 ID、优先级和122条总数不变，`MED-009`从`OPEN`收敛为`LOCKED`，其余Requirement行级状态不变；不授权实现 | 讨论正式Import与Project Undo/Redo、多文件原子事务、Stream确认、revision baseline、无baseline消费与明确接受、Media Panel、重复/变化、offline/Relink/Replace、Stream重选、URI/Save As、代表缩略图、Add交接、P1/P2资产能力及多标签隔离时读 |
| `product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md` | R1c Timeline / Editing与第一代Sequence详细产品需求基线已于2026-07-24通过战略审核，九项Timeline产品决定保持锁定；审核不授权实现 | 查阅单Sequence节目结束与可导航范围、多轨与轨道控制、selection/playhead/zoom、Append/Insert/Overwrite、move/trim/blade/delete、snapping/marker、单一线性历史、offline/changed/unverified、filmstrip、P1高级修剪/变速/多Sequence及P2 nesting/multicam边界时读 |
| `product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md` | R1d Preview / Source & Program Monitoring详细产品需求基线已于2026-07-24通过战略审核，八项产品决定保持锁定；不授权Architecture、ADR、Contract、Project JSON schema、Workspace composition、E2b2d2c3f1或实现 | 讨论Source/Program区别、transport、seek/scrub、逐帧、source range、timecode、A/V、gap/EOS、错误恢复、多标签、Canvas/Export一致性、P1/P2监看辅助及`OPEN-005/006/017/030/057–060`锁定结果时读 |
| `product/AI_EDITING_REQUIREMENTS_V0_1.md` | R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核，13 项 AI 产品决定保持锁定；`OPEN-001`–`OPEN-004`、`OPEN-016`、`OPEN-042`及`OPEN-061`–`OPEN-067`保持锁定；审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、模型/provider、网络、composition或实现 | 讨论AI/手动任选起点、组合式intent、受控节目结构action family、scope/baseline、依赖闭合局部接受、每次Accept一个历史事务、stale不rebase、单active任务与队列、关闭/候选会话、隔离Preview、混合授权、渐进式媒体上下文、标准P1解释、专业影响面板、错误及P1/P2时读 |
| `product/AUDIO_MIXING_REQUIREMENTS_V0_1.md` | R1f Audio / Mixing详细产品需求基线已于2026-07-25通过战略审核；`OPEN-036`、`OPEN-068`与`OPEN-069`三项Audio产品决定保持锁定；审核不授权实现 | 讨论Source Media/Project Mix/Preview Monitoring/Export四类边界，P0 Clip/Track level、mute/solo、Track/master meter、stereo显式channel control、history/dirty/stale/多标签，以及P1/P2 pan、bus/routing、automation、effects、loudness、变速、多机位和AI Audio时读 |
| `product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md` | R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定；审核不授权Architecture、Contract、Project JSON/Core模型、Preview/Export重构、UI、色彩库/GPU、scope算法、composition或实现 | 讨论第一代SDR / BT.709输入解释、missing确认、不可信颜色下Source受限警告查看与可靠Program/Export阻塞、统一program color intent、history/dirty/save/stale/多标签、首次P1单Video Clip手动静态基础校色与Program-only waveform/RGB Parade/vectorscope，以及P2 LUT/HDR/广色域/高级调色时读 |
| `product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md` | R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。审核只建立Product / Requirements基线，不授权Effects Architecture/ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、渲染库/GPU/effect engine、缓存/预渲染、composition、插件接口/SDK、代码实现或其他专业领域任务 | 讨论首次P1三种transition与handles、每Clip唯一Transform/Opacity、crop/blur/sharpen有序stack、固定处理顺序、Track层级合成与四种blend mode、blur/sharpen静态mask、四类Clip-local keyframe参数、五种插值、Inspector/Timeline基础编辑、transition原子恢复、Reset/Delete边界、split逐帧结果不变、错误和内置transition扩展边界时读 |
| `product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md` | R1i Titles / Graphics / Captions详细产品需求基线已于2026-07-25通过战略审核，OPEN-035保持锁定；审核只建立Product / Requirements基线，不授权Architecture、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、Delivery封装、composition或实现 | 讨论普通Title、双行Lower Third、基础Graphic、自身Fade、独立图文轨、多语言Caption Track、SRT导入候选、cue编辑/验证、Track统一样式、Burn-in/SRT sidecar、字体fallback、花字/资源/动画延期及AI Caption边界时读 |
| `product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md` | R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，OPEN-010、OPEN-040与OPEN-070～OPEN-074保持锁定；本次审核只建立Product / Requirements基线，不授权实现 | 讨论持久节目画布冻结、本地成片、全Sequence/显式In/Out、目标与覆盖、preflight/取消/逐项原子发布、Retry/当前工程新建/旧版本新目标、受控用途preset、Burn-in/SRT、当前会话等待队列、近期摘要/显式保存report、可重复性、错误恢复、Audio/Color/Effects/Titles交接及当前技术差距时读 |
| `product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md` | R1k Performance / Proxy / Cache详细产品需求基线，已于2026-07-26通过战略审核；`OPEN-012`与`OPEN-075`～`OPEN-079`保持锁定，不授权实现 | 讨论M/R设备档、基础专业建议规模、平衡响应目标、original/proxy、cache预算/清理、固定前台优先、有限analysis、终态摘要及性能验收模型时读 |
| `product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md` | Commands / Keyboard / Accessibility详细产品需求基线，已于2026-07-26通过战略审核 | 查阅第一代键盘主路径、命令入口一致性、焦点/文本输入安全、默认快捷键、固定Panel聚焦、Timeline键盘等价、非颜色表达、P0 meter摘要、关键P0读屏和Windows真实验收边界；`OPEN-011`与`OPEN-080`～`OPEN-083`保持锁定，不授权实现或正式认证 |
| `product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md` | Recovery / Diagnostics正式产品需求基线，已于2026-07-26通过战略审核 | 查阅`OPEN-013`的2分钟/5分钟触发、8/80/30天/2GiB预算与7天生命周期，`OPEN-014`的10/200MiB/30天日志与路径脱敏，以及`OPEN-084`的本地Diagnostics/Copy/Open Folder且首版无诊断包边界时读；不授权实现、网络、遥测或自动崩溃上传 |
| `product/INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md` | Interchange / Extensibility详细产品需求可评审稿，等待战略审核 | 讨论外部行业工程import/export/round-trip、unsupported与loss、媒体引用、未来扩展面、安装/权限/版本/缺失/失败、任务和报告候选时读；`REL-007`、`REL-008`保持P2 / LOCKED，`OPEN-041`仍待决，不授权设计或实现 |
| `core/TIMELINE_CORE_V0_2.md` | 当前 Core v0.2 增量领域规格 | 修改 Stream binding/presentation、视频状态、连续音频时间、A/V link 或关联原子编辑时优先读；未修改语义回看 v0.1 |
| `core/TIMELINE_CORE_PYTHON_API_V0_2.md` | 当前 Core v0.2 Python API 契约 | 修改 v0.2 Core API、关联编辑、测试或公开导入时优先读；未修改 API 回看 v0.1 |
| `core/SEQUENCE_PROGRAM_MODEL_V0_1.md` | Accepted；M1、M2与M3私有实现均已通过战略审核，其中M3由REVIEW-M3-001于2026-07-28接受；均不是当前公共API、持久化或产品能力 | 审核第一代唯一Sequence、排他1:1 graph owner、ProgramSettings最小字段、edit rate兼容投影、Model合法性、隔离foundation seam及owner-internal settings mutation时读 |
| `core/TIMELINE_CORE_V0_1.md` | Core v0.1 基础领域规格 | 回顾基础时间、实体、单 Clip 编辑和媒体时间解析语义时读 |
| `core/TIMELINE_CORE_PYTHON_API_V0_1.md` | Core v0.1 基础 Python API 契约 | 回顾 v0.2 未修改的既有 API 时读 |
| `formats/PROJECT_JSON_V0_2.md` | 当前工程保存与 v0.1 迁移格式 | 修改 Project JSON v0.2、保存/加载或迁移逻辑时读 |
| `formats/PROJECT_JSON_V0_1.md` | Project JSON v0.1 历史格式契约 | 回顾 legacy 输入和迁移前语义时读 |
| `formats/SIMPLE_PLAN_JSON_V0_1.md` | Compiler 输入格式 | 修改 Simple Plan 或 Compiler 时读 |
| `media/MEDIA_PROBE_IMPORT_V0_1.md` | 当前本地媒体 probe/import Python 契约 | 修改 optional PyAV、MediaProbe、PTS/cadence/display、真实 Asset 导入或严格 binding 选择时读 |
| `media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md` | 当前平台无关 preview audio/sample-grid/phase 契约 | 修改 visible linked audio 解析、exact ceil、绝对 output grid、physical PTS 映射、`source_time(k)` 或语言无关 audio playback 向量时读 |
| `app/APP_PYTHON_API_V0_1.md` | 当前 `movix.app` 公共 Python 导入面与能力族地图 | 查找 app 公共名称、owner module、详细契约入口、状态/revision owner或新增公开 API 时读；行为仍以对应详细契约与测试为准 |
| `app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md` | 路线 B Workspace lifecycle / command delegation 已接受目标Contract；2026-07-27经战略总对话复审，尚未实现且不是当前公共API | 审核Workspace/tab/session/runtime identity、路径registry/reservation、New/Open/Save/Close/Exit事务、current-tab delegation、origin continuation、global Export slot、revision/error/stale及现有API迁移时读 |
| `app/AV_PREVIEW_COORDINATION_V0_1.md` | 当前平台无关 A/V transport/state/ports/fakes 契约；附有明确标记的 v0.12.2 E1a composition 增量 | 修改 processed-duration master、play/pause/seek/refresh、buffer/sync、组合 EOS、错误、generation/epoch、fake、editing refresh 或 session-bound preview binding 边界时读 |
| `app/DOCUMENT_LIFECYCLE_V0_1.md` | v0.12.2 DocumentSession lifecycle、D1 command-state、30/1与E1a/E1b handoff边界；D2b2d3已完成、23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称；E2b2d2c3e1契约及E2b2d2c3e2a/e2b/e2c2 Canvas state、private adapter、runtime tuple binding与Panel adapter生命周期已完成；产品composition、唯一pump与teardown仍未实现 | 设计或实现DocumentSession、完整dirty baseline、原子保存、New/Open/Save/Save As/Close/Exit、child lifecycle、结构化异常、command-state、session stale隔离、新工程edit rate、handoff close、Canvas session/runtime binding、Timeline interaction observation、QAction snapshot/reason投影、私有dispatch、typed dialog/reinvoke、native dialog adapter、Qt token continuation、semantic theme lifecycle或shell effect/closeEvent边界时读；D2详细行为转读Command Routing契约 |
| `app/COMMAND_ROUTING_V0_1.md` | D2b2d3已完成完整Router审计，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称；E2b2d2c3e1最小Canvas / private CommandExportPort adapter边界设计及E2b2d2c3e2a/e2b私有Canvas state、adapter与runtime binding已完成，E2b2d2c3e2c2 Product Canvas / ExportPanel action adapter已实现；真实composition与唯一pump仍未实现 | 设计、实现或审核D2公共API、payload/result、fresh gate、28条route、dialog/dirty、错误映射、continuation、truth owner、private provider handoff、Canvas semantic identity、private export adapter、Product ExportPanel action adapter、E2a/E2b interaction、registry、私有Router dispatch、typed dialog/reinvoke、native dialog adapter、Qt token continuation、semantic theme owner/provider/rollback或shell effect/closeEvent边界时读 |
| `editing/PROJECT_UNIFIED_HISTORY_V0_1.md` | Accepted基础Contract；H1–H3私有实现均已通过战略审核，H3最终由REVIEW-H3-002于2026-07-28接受；`DEC-PROJECT-EDIT-001`已撤回H4 compatibility路线；AUTH-NPE-D1-001已由REVIEW-NPE-D1-002接受 | 审核跨Timeline/settings/media/AI单一线性history、唯一published state、领域before/after表示、execute/undo/redo/composite/branch/no-op/failure/stale、revision/dirty、Save/Reopen、原生Project编辑API、调用方直接迁移及旧Timeline editing删除边界时读；后继实现未授权 |
| `export/EXPORT_PLAN_V0_1.md` | 当前平台无关ExportPlan v0.1契约；v0.11.1实现，v0.11.2补齐完整颜色纯值 | 修改显式preset、top-visible节目、RenderSegment、CFR/48 kHz grid、OutputColorContract、source revision纯端口或vectors时读 |
| `export/EXPORT_BACKEND_V0_1.md` | v0.11.2 backend及v0.11.3 source color profile V2契约；最终验收完成 | 修改typed profile/spec/capability、source颜色政策/三态/assumption、PTS/audio、provider、MP4验证或原子发布时读 |
| `export/EXPORT_COORDINATION_V0_1.md` | v0.11.3 job/coordinator/Qt导出入口契约；最终验收完成，C2a/C2b增量供app消费active-job与cancel lifecycle | 修改job identity、state/progress、worker、active-job查询、cancel/retry/close、fake、Qt路径/覆盖确认/错误投影或桌面导出闭环时读 |
| `architecture/MOVIX_V2_ARCHITECTURE_V0_2.md` | v0.2 历史模块架构记录 | 回顾 UI / ViewModel 初始边界时读；当前边界先读 Context |
| `architecture/MOVIX_V2_V0_3_PLAN.md` | v0.3 最小可编辑 Timeline 已完成记录 | 回顾选择、拖动移动、app 协调者、刷新 Scene、保存 Project JSON 时读 |
| `architecture/MOVIX_V2_V0_4_PLAN.md` | v0.4 最小裁剪 Timeline 已完成记录 | 回顾单 Clip 向内裁剪、协调者、Qt 手柄与保存闭环时读 |
| `architecture/MOVIX_V2_V0_5_PLAN.md` | v0.5 双向裁剪已完成记录 | 设计 Core 双向裁剪语义、复用 trim API、Qt 向外反馈与验收时读 |
| `architecture/MOVIX_V2_V0_6_PLAN.md` | v0.6 可撤销编辑基础设施已完成并验收 | 设计 editing 模块、命令历史、undo/redo、redo 分支和保存基线时读 |
| `architecture/MOVIX_V2_V0_7_PLAN.md` | v0.7 结构性编辑可撤销闭环已完成并验收 | 回顾 delete / split undo/redo、多实体原子性和平台无关历史时读 |
| `architecture/MOVIX_V2_V0_8_PLAN.md` | v0.8 全阶段已完成 | 回顾 media time resolver/语言无关向量、playhead/app、PyAV Qt 私有真实媒体预览、fixture 与阶段验收时读 |
| `architecture/MOVIX_V2_V0_9_PLAN.md` | v0.9 全阶段已完成并最终验收 | 回顾真实素材探测/导入、最小 Qt 产品接入、显式 cadence scan、物理容器流绑定、与 binding 解耦的 A/V Clip 关系、连续音频逻辑时间、Project JSON v0.2、跨 Track 原子编辑和多成员 history 时读 |
| `architecture/MOVIX_V2_V0_10_PLAN.md` | v0.10 全阶段已于 2026-07-16 最终完成 | 回顾带声音 A/V 同步预览、processed-duration master、Qt transport、错误、生命周期和完成证据时读 |
| `architecture/MOVIX_V2_V0_11_PLAN.md` | v0.11.1–v0.11.3及v0.11全阶段已于2026-07-16最终完成 | 回顾最小硬切MP4、颜色政策、原子输出、job/进度/取消、Qt入口和阶段拆分时读 |
| `architecture/MOVIX_V2_V0_12_PLAN.md` | 历史阶段计划；既有 foundation 状态保持，单活动工程 composition 已由路线 B 后继边界替代 | 回顾`.movix`、DocumentSession、Product Shell/theme/Menu/Toolbar、current-only runtime、Canvas/Export foundation、Qt command pipeline和历史实现证据时读；不得据此继续旧单活动 composition |
| `architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md` | 已接受；路线 B Workspace / per-tab session/runtime / 可重建Qt View composition长期架构，不授权 Contract 或实现 | 设计或审核多工程标签 owner、canonical path registry、current-tab command delegation、global task arbitration、New/Open/Close/Exit、stale callback、语义/测试向量迁移、composition root和v0.12替代边界时读 |
| `architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md` | Accepted；2026-07-27经战略总对话审核接受但不自动授权实现；M1–M3/H1–H3私有实现已分别通过战略审核，后续子批次未授权 | 审核排他1:1 graph ownership、标准Timeline结构、ProgramSettings owner、统一Project history/revision、Program Semantic Evaluation与consumer preflight分离、v0.2迁移及五子批次产品闭环时读 |
| `architecture/MOVIX_V2_PORTABILITY_STRATEGY.md` | desktop-first 下的可移植性与 Qt 正式产品边界；旧“非专业 NLE”能力上限已明确标记为历史 | 讨论桌面/未来移动顺序、专业 Qt 产品职责、Core 可移植性、媒体/导出平台边界或未来原生 Core 时读 |
| `adr/0001-desktop-playback-backend-and-master-clock.md` | 已接受；2026-07-16 终审并授权 v0.10.3 | 审核或实现第一代桌面 PyAV/QAudioSink backend、processed-duration master、格式协商、替换触发条件与真实设备验证时读 |
| `adr/0002-desktop-export-codec-provider-and-distribution.md` | Accepted；v0.11最终证据已回写；正式分发责任已从v0.12延后到未来发布阶段 | 审核桌面MP4开发/reference与release candidate provider、编码策略、PyAV/FFmpeg build、native AAC/MP4、GPL/LGPL、地区专利责任与分发证据时读 |
| `adr/0003-workspace-per-tab-session-and-composition-ownership.md` | 已接受；路线 B Workspace、per-tab session/runtime、两层命令路由、global Export slot、可重建Qt View与语义证据复用决策 | 审核长期 owner 方案、被拒绝替代、现有类迁移、后继 Contract 和 implementation 验证义务时读 |
| `adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md` | Accepted；2026-07-27经战略总对话审核接受，实施授权为无 | 审核Sequence排他graph owner、ProgramSettings归属、`movix.program`共享semantic evaluation、consumer preflight分离、被拒绝方案和替换触发条件时读 |

## 4. 文档分层

Movix v2的长期真实来源按并行职责协作：Product / Requirements决定用户需要什么；Architecture / ADR约束长期边界、所有权和依赖方向；Contract与契约测试固定公开行为、数据格式和不变量；Plan安排实施顺序；代码与测试反映当前实际行为。Product / Requirements与Architecture / ADR冲突时必须显式评审，任何一方都不得静默覆盖另一方。当前仓库文档分为以下五类。第一代P0/P1详细产品需求阶段已经收口：R1a～R1k、Commands / Keyboard / Accessibility与Recovery / Diagnostics均已形成通过战略审核的详细产品需求基线。Interchange / Extensibility仅有等待战略审核的未来P2可评审稿，不是正式基线；Release / Platform、Account / Cloud Project / Sync、Collaboration与Mobile继续延期，不建立详细需求。

### 4.1 Context 层

短文档，只保存当前开发需要的最小上下文。

当前文件：

```text
docs/PROJECT_CONTEXT.md
```

要求：

- 尽量短。
- 只写当前事实和下一步。
- 过期就更新，不追加历史流水账。
- AI 协作时优先读取它。

### 4.2 Product 层

记录长期产品定位、总需求矩阵和领域详细需求，不承载 API、数据结构或实现对象图。

当前文件：

```text
docs/product/MOVIX_V2_PRODUCT.md
docs/product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md
docs/product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md
docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md
docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md
docs/product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md
docs/product/AI_EDITING_REQUIREMENTS_V0_1.md
docs/product/AUDIO_MIXING_REQUIREMENTS_V0_1.md
docs/product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md
docs/product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md
docs/product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md
docs/product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md
docs/product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md
docs/product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md
docs/product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md
docs/product/INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md
```

要求：

- 产品定位回答服务谁、长期方向和边界。
- 总需求矩阵回答用户任务、优先级、决策状态和可观察验收。
- Workspace / Project 的 11 项产品决定已锁定，R1a 详细产品需求基线已于 2026-07-24 通过战略审核；这不代表相关 Architecture、Contract、composition 或代码已获批。
- R1b Media / Asset Management详细产品需求基线已于2026-07-24通过战略审核，13项Media产品决策保持锁定；审核通过只建立Product / Requirements基线，不授权Architecture、Contract、Project JSON schema、workspace composition或实现。
- R1c Timeline / Editing与第一代Sequence详细产品需求基线已于2026-07-24通过战略审核，`OPEN-007/029/031/043/044/045/054/055/056`九项Timeline产品决定保持锁定；审核不授权Architecture、ADR、Contract、Project JSON schema、Workspace composition或实现。
- R1d Preview / Source & Program Monitoring详细产品需求基线已于2026-07-24通过战略审核，八项产品决定保持锁定；`OPEN-057`–`OPEN-060`保持稳定登记。审核通过只建立Product / Requirements基线；Architecture、ADR、Contract、Project JSON schema、Workspace composition、E2b2d2c3f1与实现继续暂停。
- R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核，13 项 AI 产品决定保持锁定。`OPEN-001`–`OPEN-004`、`OPEN-016`、`OPEN-042`及`OPEN-061`–`OPEN-067`保持锁定。审核通过只建立Product / Requirements基线，不授权AI Architecture、ADR、Contract、Project JSON/Simple Plan schema、模型/provider、网络、账号、Workspace composition、E2b2d2c3f1或代码实现。
- R1f Audio / Mixing详细产品需求基线已于2026-07-25通过战略审核，`OPEN-036`、`OPEN-068`与`OPEN-069`三项Audio产品决定保持锁定。审核只建立Product / Requirements基线，不授权Audio Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、DSP、mixer graph、automation/effect owner、time-stretch库、composition或代码实现；Project mix、统一历史、多标签runtime、Preview/Export统一mix、automation/effect/speed模型和Performance数值仍是实现缺口。
- R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定。`OPEN-037`已按第一代SDR / BT.709、missing确认、不可信颜色下Source受限警告查看与可靠Program/Export阻塞、统一program color intent、首次P1单Video Clip手动色温/色调等静态基础校色与Program-only三种scopes、P2 LUT/HDR/高级调色完整收敛。当前Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 116 / 0 / 6`；稳定决策为84项、已锁定83项、待决1项。R1g审核只建立Product / Requirements基线，不授权Color Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、色彩库/GPU、scope算法、composition或代码实现；第一代P0/P1详细产品需求阶段已收口，Interchange / Extensibility只建立未来P2可评审稿，Release / Platform、Cloud、Collaboration与Mobile继续延期。
- R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。三种transition与严格handles、每Clip唯一Transform/Opacity、crop/blur/sharpen有序stack、固定处理顺序、四种blend、静态mask、四类keyframe参数、五种插值、transition原子恢复、Effect/Mask reset与delete边界、split逐帧结果不变和错误行为保持不变。当前Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 116 / 0 / 6`；稳定决策为84项、已锁定83项、待决1项。审核只建立Product / Requirements基线；Effects Architecture/ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、渲染库/GPU/effect engine、缓存/预渲染系统、composition、插件接口/SDK、代码实现和其他专业领域任务继续暂停。
- R1i Titles / Graphics / Captions详细产品需求基线已于2026-07-25通过战略审核，OPEN-035保持锁定；具体行为继续按普通Title、双行Lower Third、基础Graphic、自身Fade、独立图文轨、多语言Caption Track、SRT候选、统一样式、Burn-in/SRT sidecar、字体fallback、花字与AI边界收敛。当前Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 116 / 0 / 6`；稳定决策为84项、已锁定83项、待决1项。本次审核只建立Product / Requirements基线，不授权Architecture、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、Delivery封装、composition或实现。
- R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，`OPEN-010`、`OPEN-040`与`OPEN-070`–`OPEN-074`保持锁定。基线覆盖持久节目画布冻结、可靠本地成片、Retry/当前工程新建/旧版本新目标、受控用途preset、逐项原子多文件字幕交付、当前会话等待队列、一组Sequence In/Out、近期摘要/显式保存report、可重复性和错误恢复。R0 Requirement、优先级和行级状态不变；本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、UI、Delivery实现或代码实施。
- R1k Performance / Proxy / Cache详细产品需求基线已于2026-07-26通过战略审核。`OPEN-012`以D-B / S-A / R-B复合结果锁定M/R双设备档、基础专业软建议规模与平衡响应目标，`OPEN-075`～`OPEN-079`依次锁定建议后确认proxy、自适应cache预算、固定前台优先、有限确定性派生与20项或30天近期终态摘要；历史A/B/C只说明取舍，不构成并行政策，不授权Architecture、Contract、composition、benchmark或实现。
- Commands / Keyboard / Accessibility详细产品需求基线已于2026-07-26通过战略审核。`OPEN-011`复合锁定关键P0读屏与Windows单一主平台，`OPEN-080`～`OPEN-083`锁定受控快捷键定制分层、固定Panel聚焦、专业基础Timeline键盘等价及P0 meter/P1 scope分层摘要；审核只建立Product / Requirements基线，不授权Architecture、Contract、正式OS支持矩阵、无障碍认证、composition、Qt/UI、benchmark或实现。
- Recovery / Diagnostics详细产品需求基线已于2026-07-26通过战略审核；`OPEN-013`复合锁定`C-B / R-B / L-B`，`OPEN-014`复合锁定`S-B / P-B`，`OPEN-084`锁定方案A。R0 Requirement、优先级和行级状态不变；不授权Architecture、ADR、Contract、Project JSON/Core、Recovery格式、日志框架/schema/目录、composition、Qt/UI、实现、诊断包、网络发送、遥测或自动崩溃上传。
- Interchange / Extensibility详细产品需求可评审稿，等待战略审核；其中`IEX-REQ-*`、`IEX-SC-*`与`IEX-DEC-CAND-*`只是领域评审材料，不新增R0 Requirement或稳定OPEN ID。`REL-007`、`REL-008`继续为P2 / LOCKED，`OPEN-041`仍是唯一待决稳定决定；不授权Architecture、ADR、Contract、格式schema、插件API/SDK、第三方库选型、composition、Qt/UI、实现或测试。
- 专业领域详细需求保持用户行为层表达，不代替 Architecture、Contract 或实施 Plan。
- 已有代码或阶段 Plan 不能自动覆盖 OPEN 产品决定。

### 4.3 Contract 层

详细契约文档，用于固定模块行为。

当前文件：

```text
docs/core/TIMELINE_CORE_V0_1.md
docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md
docs/core/TIMELINE_CORE_V0_2.md
docs/core/TIMELINE_CORE_PYTHON_API_V0_2.md
docs/core/SEQUENCE_PROGRAM_MODEL_V0_1.md
docs/formats/PROJECT_JSON_V0_1.md
docs/formats/PROJECT_JSON_V0_2.md
docs/formats/SIMPLE_PLAN_JSON_V0_1.md
docs/media/MEDIA_PROBE_IMPORT_V0_1.md
docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md
docs/app/APP_PYTHON_API_V0_1.md
docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md
docs/app/AV_PREVIEW_COORDINATION_V0_1.md
docs/app/DOCUMENT_LIFECYCLE_V0_1.md
docs/app/COMMAND_ROUTING_V0_1.md
docs/editing/PROJECT_UNIFIED_HISTORY_V0_1.md
docs/export/EXPORT_PLAN_V0_1.md
docs/export/EXPORT_BACKEND_V0_1.md
docs/export/EXPORT_COORDINATION_V0_1.md
```

要求：

- 修改实现前先看对应契约。
- 修改行为后同步更新契约。
- 不把临时想法写进契约。

### 4.4 Plan 层

阶段计划、架构草案与已完成的阶段记录。

当前文件：

```text
docs/architecture/MOVIX_V2_ARCHITECTURE_V0_2.md
docs/architecture/MOVIX_V2_V0_3_PLAN.md
docs/architecture/MOVIX_V2_V0_4_PLAN.md
docs/architecture/MOVIX_V2_V0_5_PLAN.md
docs/architecture/MOVIX_V2_V0_6_PLAN.md
docs/architecture/MOVIX_V2_V0_7_PLAN.md
docs/architecture/MOVIX_V2_V0_8_PLAN.md
docs/architecture/MOVIX_V2_V0_9_PLAN.md
docs/architecture/MOVIX_V2_V0_10_PLAN.md
docs/architecture/MOVIX_V2_V0_11_PLAN.md
docs/architecture/MOVIX_V2_V0_12_PLAN.md
docs/architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md
docs/architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md
docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md
```

要求：

- 记录阶段方向、边界、验收与历史决策。
- 不替代具体 API 契约。
- 阶段变化时可以新增新版本文档。

### 4.5 ADR 层

聚焦、可追踪的长期架构决策记录。编号使用四位单调序号，文件名采用 `NNNN-kebab-case.md`；状态与实现授权分别明确，只有已接受且明确授权的范围才能进入实施。

当前文件：

```text
docs/adr/0001-desktop-playback-backend-and-master-clock.md
docs/adr/0002-desktop-export-codec-provider-and-distribution.md
docs/adr/0003-workspace-per-tab-session-and-composition-ownership.md
docs/adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md
```

要求：

- 一份 ADR 只处理一个明确决策；记录 Context、Decision、alternatives、consequences、limitations、replacement triggers 和验证义务。
- 方向或证据变化时更新状态/后续 ADR，不靠聊天记录覆盖长期事实。
- ADR 不替代公开行为契约、阶段计划或当前上下文。

## 5. 上下文爆炸控制规则

1. 每个新任务先读 `PROJECT_CONTEXT.md`。
2. 只读取和当前任务相关的详细文档。
3. 新增长文档时，必须在本文件登记。
4. 重大方向变化时，更新 `PROJECT_CONTEXT.md`，不要让它过期。
5. 已被替代的文档不要继续扩写，应标记 superseded 或移入后续 archive。
6. 具体决策如果反复出现，后续改用 ADR 记录，不塞进长规格文档。
7. README 只做项目入口，不承载全部设计细节。

## 6. 当前目录结构

当前采用一层分类：

```text
docs/
├── DOCUMENTATION_INDEX.md
├── PROJECT_CONTEXT.md
├── product/
├── architecture/
├── adr/
├── core/
├── editing/
├── formats/
├── media/
├── export/
└── app/
```

后续文档继续增加时，再考虑新增：

```text
docs/archive/
```

建议用途：

- `docs/archive/`：已经过期但需要保留的历史文档。
