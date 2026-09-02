# Movix v2 文档入口

本文只负责导航：告诉开发者和AI协作者应该读哪份文档、每份文档承担什么职责。当前阶段、已完成能力、测试基线和下一战略门统一见[PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)，不在本索引重复维护历史流水。

## 1. 默认阅读链

```text
AGENTS.md
    ↓ 项目协作、依赖、测试和文档规则
docs/PROJECT_CONTEXT.md
    ↓ 当前事实、关键不变量与下一战略门
docs/DOCUMENTATION_INDEX.md
    ↓ 按任务定位
Product / Architecture / ADR / Contract / API Map
    ↓
owner module / package __all__ / 契约测试
```

默认只读`PROJECT_CONTEXT.md`；然后根据任务定向读取详细文档。不要每次通读全部docs，也不要用聊天记录或已完成Plan覆盖当前Contract。

真实来源分工：

| 问题 | 真实来源 |
| --- | --- |
| 用户需要什么 | Product / Requirements |
| owner、依赖与长期边界 | Accepted Architecture / ADR |
| 公开行为、数据格式与不变量 | Contract与契约测试 |
| 当前实际运行行为 | 代码与测试结果 |
| 当前阶段和下一步 | `PROJECT_CONTEXT.md` |
| 当前公共导入名称 | package `__all__`；API Map只做导航 |
| 已完成阶段为什么这样实现 | 对应Plan与Git历史 |

来源冲突时必须停止并显式评审，不得静默选择。

## 2. Product / Requirements

Product文档只定义用户目标、优先级、决定和可观察验收，不定义Python类型、owner module或实现对象图。

| 文档 | 状态与用途 |
| --- | --- |
| [MOVIX_V2_PRODUCT.md](product/MOVIX_V2_PRODUCT.md) | 当前desktop-first、not desktop-only、AI-first专业NLE定位 |
| [DESKTOP_EDITOR_REQUIREMENTS_V0_1.md](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) | 第一代桌面编辑器总需求矩阵与P0/P1/P2边界 |
| [WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md](product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) | Workspace、多工程标签、Project lifecycle与隔离需求基线 |
| [MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md](product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | Import、Asset、binding、offline/relink/replace与媒体revision需求基线；v0.4-only admission reset及本批cutover已Accepted，完整Media Product仍未完成 |
| [TIMELINE_EDITING_REQUIREMENTS_V0_1.md](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | Timeline、Sequence、编辑、selection、history与P1/P2剪辑需求基线；独立音频Accepted目标固定link只拥有编辑关系，unlink不改变节目声音 |
| [PREVIEW_MONITORING_REQUIREMENTS_V0_1.md](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | Source/Program Monitoring、transport、多标签预览与Accepted v0.4-only admission需求 |
| [AI_EDITING_REQUIREMENTS_V0_1.md](product/AI_EDITING_REQUIREMENTS_V0_1.md) | AI intent、candidate、accept、stale与history需求基线 |
| [AUDIO_MIXING_REQUIREMENTS_V0_1.md](product/AUDIO_MIXING_REQUIREMENTS_V0_1.md) | Audio/Mixing P0、首次P1与长期专业边界；独立音频Accepted目标固定零/一/多项贡献语义及mixer缺失时的显式阻塞 |
| [COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md](product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) | SDR/BT.709、确认、grading与scopes需求基线 |
| [EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md](product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) | transition、effect、mask、transform与keyframe需求基线 |
| [TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md](product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) | Title、Graphic、Caption、SRT与字体需求基线 |
| [EXPORT_DELIVERY_REQUIREMENTS_V0_1.md](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | Delivery范围、队列、retry、report、多文件发布与Accepted v0.4-only admission需求 |
| [PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md](product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) | M公开基线、A基础专业规模软建议、设备无关观察/诚实报告、proxy、cache与有限analysis需求基线；006A已撤销旧R档、固定响应数值及C4 campaign门 |
| [COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md](product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) | 命令、快捷键、焦点、键盘和Windows辅助技术需求基线 |
| [RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md](product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | Recovery、日志、Diagnostics与隐私需求基线；001D7R 已接受 Windows 固定两跳正式入口，001E2 已锁定固定最小收录与 Debug-only terminal projection，`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 已接受 lifecycle/fatal-only runtime、Windows file policy 和唯一 Qt fatal composition；`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted` 已接受001E4/001E4R形成的唯一 Diagnostics command/effect/menu target、23/6可用性、隐私、handoff与异步dialog设计；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 已接受当前受限 View/Details/Copy/Open Folder 子集，001E4/001E4R/001E4R2保留历史DECIDED；`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`已登记 C4 当前唯一 renderer 与 Normal/Debug RHI evidence 为`VERIFIED`；完整 RDI 场景、手动清理、typed/stdlib adapters、Linux 与完整 Product 仍未完成 |
| [INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md](product/INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md) | 未来P2可评审稿，尚不是正式基线 |

第一代P0/P1详细需求已经收口，但不自动授权Architecture、Contract、schema、composition或实现。稳定决定与待决集合的当前摘要只在`PROJECT_CONTEXT.md`维护。

## 3. Contract与当前API导航

### 3.1 Package API Map

| 文档 | 用途 |
| --- | --- |
| [PYTHON_PACKAGE_API_MAPS.md](PYTHON_PACKAGE_API_MAPS.md) | 所有带`__all__`的Python包当前公共名称、owner module、能力族及Contract/测试入口 |
| [APP_PYTHON_API_V0_1.md](app/APP_PYTHON_API_V0_1.md) | `movix.app` 134项当前公共API的细分能力地图；代码`__all__`是最终oracle |

API地图不是计划API清单、runtime manifest或数据结构大全。计划名称和私有foundation只留在对应Design/Contract；公共导入测试直接验证代码`__all__`，不解析Markdown。

### 3.2 Core与格式

| 文档 | 什么时候读 |
| --- | --- |
| [TIMELINE_CORE_V0_2.md](core/TIMELINE_CORE_V0_2.md) | 修改当前Core v0.2 Stream、link、连续音频时间、display或关联原子语义 |
| [TIMELINE_CORE_PYTHON_API_V0_2.md](core/TIMELINE_CORE_PYTHON_API_V0_2.md) | **Historical / Superseded**：回顾旧Timeline API与`TimelineEditSession`；§12只登记当前Core中的独立音频/unlink Accepted语义，当前公共API仍以代码`__all__`为准 |
| [TIMELINE_CORE_V0_1.md](core/TIMELINE_CORE_V0_1.md) | 回顾v0.2未替代的基础领域语义 |
| [TIMELINE_CORE_PYTHON_API_V0_1.md](core/TIMELINE_CORE_PYTHON_API_V0_1.md) | 回顾v0.2未替代的基础Python API |
| [SEQUENCE_PROGRAM_MODEL_V0_1.md](core/SEQUENCE_PROGRAM_MODEL_V0_1.md) | 修改当前单Sequence/单graph、ProgramSettings、无rate Timeline及Core Project模型 |
| [PROJECT_JSON_V0_4.md](formats/PROJECT_JSON_V0_4.md) | Accepted唯一`movix.project.v0.4` Core reader/writer、自包含完整性规则、Asset semantic locator/expected baseline、document context与Save As编码不变量；独立音频复用现有Clip/link schema，不新增持久字段 |
| [PROJECT_JSON_V0_3.md](formats/PROJECT_JSON_V0_3.md) | **Historical / Superseded**：只回顾v0.3格式与单graph来源；不再拥有runtime reader/migration |
| [PROJECT_JSON_V0_2.md](formats/PROJECT_JSON_V0_2.md) | 回顾legacy v0.2输入与历史格式；不是当前writer Contract |
| [PROJECT_JSON_V0_1.md](formats/PROJECT_JSON_V0_1.md) | 回顾legacy v0.1输入与历史格式；不是当前writer Contract |
| [SIMPLE_PLAN_JSON_V0_1.md](formats/SIMPLE_PLAN_JSON_V0_1.md) | Accepted输入格式与v0.4-only locator边界：`assets[].uri`经唯一strict local codec生成semantic target，固定baseline=None且不增加fallback；001A已实现compiler片段 |

### 3.3 Program、Editing、Media与Export

| 文档 | 什么时候读 |
| --- | --- |
| [PROGRAM_SEMANTIC_EVALUATION_V0_1.md](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) | 实现、消费或审核跨Preview/Export共享的只读Program语义；§§2–25保留历史linked-only决策并说明当前迁移后的实现，§26记录独立音频边界：video可选、有序audio contributions、零项静音及多项mix capability |
| [PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md) | 既有设计/实现与v0.4-only reset及本批cutover均已Accepted；fresh unverified在证据完整时可READY，历史阻塞/Accept路线已退出；当前公共API仍以代码为准 |
| [PROJECT_UNIFIED_HISTORY_V0_1.md](editing/PROJECT_UNIFIED_HISTORY_V0_1.md) | 当前`movix.editing`公共API与Project统一history、`ProjectSession`唯一commit/history边界 |
| [EXPECTED_MEDIA_BASELINE_V0_1.md](media/EXPECTED_MEDIA_BASELINE_V0_1.md) | **v0.4-only Media Admission reset已Accepted**，固定五态矩阵与删除Accept/legacy/opaque路线；当前产品路线为Open、Preview与Export，正式Import/Replace/Relink和完整Media Panel仍是后续Product缺口 |
| [MEDIA_PROBE_IMPORT_V0_1.md](media/MEDIA_PROBE_IMPORT_V0_1.md) | 修改probe/import、cadence、display、binding或Asset原子导入 |
| [AUDIO_PLAYBACK_RESOLUTION_V0_1.md](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md) | 修改preview audio节目解析、sample grid、PTS或resampler phase；§13是只消费exact Audio Stream的source-independent decoder Accepted目标 |
| [EXPORT_PLAN_V0_1.md](export/EXPORT_PLAN_V0_1.md) | 修改ExportPlan、preset、segment、CFR/audio grid或source revision纯契约；§13固定Export消费共享有序audio contributions并在mixer缺失时preflight阻塞 |
| [EXPORT_BACKEND_V0_1.md](export/EXPORT_BACKEND_V0_1.md) | 修改profile/spec/capability、颜色、PyAV backend、MP4验证或原子发布 |
| [EXPORT_COORDINATION_V0_1.md](export/EXPORT_COORDINATION_V0_1.md) | 修改job identity、state/progress、worker、cancel/retry/close或Qt导出入口 |

### 3.4 App、Workspace与Preview

当前 Local Diagnostics path 状态：`INVESTIGATE-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4 = DECIDED` 保留为历史调查，`REVIEW-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4R = Accepted` 作为设计登记，`REVIEW-IMPL-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F5 = Accepted` 已完成当前 Windows provider 实施复审；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 已完成当前 Diagnostics 产品面实施复审。已核实 15700/122 flags、fail-closed、单一真实 `Path`、无 package family/环境变量/路径 fallback、异常与释放边界；完整 Diagnostics 与 Windows 支持矩阵仍不在范围。详细规则见 [Local Diagnostics Runtime v0.1](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §23.5、§24。

| 文档 | 什么时候读 |
| --- | --- |
| [DOCUMENT_LIFECYCLE_V0_1.md](app/DOCUMENT_LIFECYCLE_V0_1.md) | 历史/被替代：回顾旧单`DocumentSession` lifecycle、storage与command foundation；不是当前session/lifecycle authority |
| [COMMAND_ROUTING_V0_1.md](app/COMMAND_ROUTING_V0_1.md) | 历史/被替代：回顾旧Command Router路线；不是当前Router或command owner authority |
| [AV_PREVIEW_COORDINATION_V0_1.md](app/AV_PREVIEW_COORDINATION_V0_1.md) | 修改A/V transport、clock/device/decoder ports、buffer/sync、EOS、error或preview close；§24固定Preview消费共享有序audio contributions、exact Audio Stream及mixer缺失阻塞 |
| [WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) | 修改当前Workspace、每标签`ProjectSession`、runtime identity、lifecycle、path registry或`WorkspaceCommandRouter` delegation；`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted` 保留001E4/001E4R的设计 Accepted 与历史28/6/11记录；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 登记当前29/7/12、23/6、shared Router/effect executor、异步dialog及Project不变量；`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`已将 C4 单 renderer、清理及 Normal/Debug RHI evidence 收口为`VERIFIED` |
| [LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) | **B2/001C3/001E2 设计均 Accepted；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 与 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted` 保持；001E4/001E4R/001E4R2保留历史DECIDED。** `REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 已接受当前唯一 runtime handoff、29/7/12、23/6、View/Details/Copy/Open Folder/Retry 与不变量；`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`已登记 C4 当前 Normal/Debug RHI evidence 为`VERIFIED`；完整 Product、手动清理、typed/stdlib adapters、完整 PySide6 矩阵和 Linux 仍未完成 |
| [DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md](app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) | **Windows实现收口Accepted；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`；A-D当前Windows实现门已关闭**；001D7R 已接受固定两跳入口与两项 smoke，001E2 已固定 Debug-only terminal projection，001E1 已接受 lifecycle/fatal-only runtime 与入口的单一 handoff/composition 交接；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 已登记当前 Welcome/Editor Diagnostics 子集；Linux/跨平台/完整无障碍/完整Desktop UI/完整Debug/完整Diagnostics Product/正式OS矩阵仍未完成 |

## 4. 数据结构与状态模型导航

不建立全局`DATA_STRUCTURES`或`MODELS`大全。按owner进入详细Contract：

| 数据/状态族 | Owner与详细Contract |
| --- | --- |
| `Project`, `Timeline`, `Track`, `Clip`, `Stream`, link, `Time` | `movix.core`；Core v0.1/v0.2领域与Python API Contract |
| `Sequence`, `ProgramSettings`, graph ownership | 当前`movix.core`；Sequence / Program Model与Sequence Architecture |
| Project JSON schema、reader与writer | 当前代码reader/writer为v0.4唯一产品路径；v0.1-v0.3 runtime reader/migration已删除；首次发布前破坏性切换政策见[ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md) |
| Project transaction/history/edit façade | 当前`movix.editing` + 每标签`ProjectSession`；Project-level Unified History |
| Program Semantic Evaluation、source dependency与共同capability requirement | `movix.program`；[Program Semantic Evaluation](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)（当前实现为可选video、有序audio contributions、audio-only与link/unlink独立贡献；§26保留边界与多贡献mix capability要求） |
| Program Consumer Preflight共同词汇/判定与Preview/Export专属policy | `movix.preflight`拥有47项共同纯API；app/export各自拥有最终adapter、policy/result/lifecycle；见[Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)与[Python Package API Maps](PYTHON_PACKAGE_API_MAPS.md) |
| Media probe/import/binding/audio time与expected-media observation/comparison | `movix.media`；Media Probe / Import、Audio Playback Resolution与[Expected Media Baseline](media/EXPECTED_MEDIA_BASELINE_V0_1.md)；Media admission/preflight拥有exact Audio Stream binding、首PTS、offset、sample rate与revision比较 |
| Project/session、storage、semantic baseline、dirty、revision与commit | 当前`movix.app.ProjectSession`；Workspace Lifecycle、Unified History与Project JSON v0.4 Contract |
| Command invocation/result/dialog/effect/continuation与状态投影 | 当前`movix.app.workspace_commands`与唯一`WorkspaceCommandRouter`；Workspace Lifecycle / Command Delegation |
| 旧`DocumentSession`与旧Command Router | 历史/被替代；Document Lifecycle与Command Routing只解释旧路线 |
| A/V preview runtime state与ports | `movix.app`；A/V Preview Coordination |
| Workspace/tab/session/runtime lifecycle、path registry与global Export lease | 当前`movix.app.Workspace`；Workspace Lifecycle / Command Delegation |
| application run、Diagnostics event correlation、redaction 与 local sinks | `movix.app` application-global Diagnostics runtime；[Local Diagnostics Runtime v0.1](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md)；B2/001C3/001E2 为 Accepted 设计，001E1 已接受 lifecycle/fatal-only 私有实现与唯一 production composition，001D7R 已接受固定两跳 Windows entry；001E5 已接受001E4/001E4R的唯一 command/effect/menu future target、23/6可用性、异步dialog、隐私与私有composition handoff设计，001E4/001E4R/001E4R2保留历史DECIDED；无新增公共 API，剩余 Diagnostics 产品闭环未完成 |
| Export plan/profile/capability/backend/job | `movix.export`；三份Export Contract |
| ViewModel、Qt adapter与render state | `movix.ui` / `movix.ui.qt`；对应阶段Plan与测试，不进入Project真相 |

字段、枚举值、状态机、revision、错误和continuation只由上述owner Contract拥有；API地图只链接，不复制。

## 5. Architecture与阶段Plan

| 文档 | 状态与用途 |
| --- | --- |
| [MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md](architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md) | Accepted路线B长期Workspace/per-tab composition架构 |
| [MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) | **Accepted；Windows Chrome D与Application Entry/Welcome Windows D当前实现门均已关闭**；004D2/004D3及`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G`状态已同步；`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`登记 Qt Quick Timeline 单 renderer 当前切换、清理与约定 GUI/RHI evidence 为`VERIFIED`。Windows是当前Desktop主门；Linux兼容、系统阴影、完整主题/平台矩阵、Desktop UI与Product仍未完成 |
| [MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) | **Accepted设计收口；`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`登记 Widgets壳 + 唯一 `QQuickView` container Timeline叶子已完成单 renderer 原子切换并为`VERIFIED`**；009B consumer-ready合同、用户结果保留矩阵、延期范围与原子删除manifest作为历史设计依据保留；C5、完整Timeline/Product、真实media performance与发布仍未完成 |
| [MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md](architecture/MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md) | **Accepted；004D2作为004D3最终集成的一部分接受，004D3 Accepted**；当前Windows style仅补`WS_THICKFRAME`，maximize/restore统一`ShowWindow(hwnd, 3/9)`，Qt拥有可见状态投影，DWM按状态投影，Win+Arrow/Edge Snap正式`movix`证据已通过。系统阴影、Snap Layout、fullscreen正式入口、完整平台/Product状态仍未完成 |
| [MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md](architecture/MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md) | **Accepted设计；Compact Menu、Window Chrome 004D2/004D3与Application Entry/Welcome Windows D状态已同步**；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`；`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted` 保持001E4/001E4R的Diagnostics设计与历史DECIDED状态；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 已登记当前根层 Diagnostics 与共享路由；Recent Projects、完整视觉/平台/Product状态仍未完成，Linux兼容属于未来统一平台门 |
| [MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md](architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md) | Accepted Sequence/Program、统一history与semantic evaluation架构；§19接受独立音频owner/依赖、source-independent decoder、Diagnostics复用及mixer延期边界 |
| [MOVIX_V2_PORTABILITY_STRATEGY.md](architecture/MOVIX_V2_PORTABILITY_STRATEGY.md) | desktop-first下的平台与未来移动边界；Windows当前主门，Linux未来统一兼容门 |
| [MOVIX_V2_ARCHITECTURE_V0_2.md](architecture/MOVIX_V2_ARCHITECTURE_V0_2.md) | v0.2历史模块架构记录 |
| [v0.3](architecture/MOVIX_V2_V0_3_PLAN.md)、[v0.4](architecture/MOVIX_V2_V0_4_PLAN.md)、[v0.5](architecture/MOVIX_V2_V0_5_PLAN.md)、[v0.6](architecture/MOVIX_V2_V0_6_PLAN.md)、[v0.7](architecture/MOVIX_V2_V0_7_PLAN.md)、[v0.8](architecture/MOVIX_V2_V0_8_PLAN.md)、[v0.9](architecture/MOVIX_V2_V0_9_PLAN.md)、[v0.10](architecture/MOVIX_V2_V0_10_PLAN.md)、[v0.11](architecture/MOVIX_V2_V0_11_PLAN.md) | 已完成阶段的设计、拆分、验收与历史证据 |
| [MOVIX_V2_V0_12_PLAN.md](architecture/MOVIX_V2_V0_12_PLAN.md) | v0.12历史阶段包络；既有foundation状态保留，旧单活动composition已被路线B替代 |

已完成Plan解释历史，不覆盖当前Product、Accepted Architecture/ADR、Contract或Context。新的渐进实现优先写入已有阶段文档合适章节，不为每个小批次新增长文档。

## 6. ADR

| 文档 | 决策 |
| --- | --- |
| [ADR-0001](adr/0001-desktop-playback-backend-and-master-clock.md) | 第一代桌面playback backend与master clock |
| [ADR-0002](adr/0002-desktop-export-codec-provider-and-distribution.md) | 桌面Export codec provider与分发责任 |
| [ADR-0003](adr/0003-workspace-per-tab-session-and-composition-ownership.md) | Workspace、per-tab session/runtime与composition owner |
| [ADR-0004](adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md) | Sequence graph owner与共享Program Semantic Evaluation |
| [ADR-0005](adr/0005-spectrum-visual-and-fluent-window-behavior-authority.md) | Spectrum 2 可见 UI、Fluent/Windows Window Chrome 行为、Qt adapter 与 Product/Movix owner 边界 |
| [ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md) | **Accepted且仍是唯一兼容政策来源**；v0.4-only Media Admission reset及本批原子cutover已Accepted |
| [ADR-0007](adr/0007-widgets-shell-qt-quick-timeline-renderer.md) | **Accepted设计决策**；Widgets壳、单一Qt Quick Timeline叶子、唯一 `QQuickView + QWidget.createWindowContainer()` embedding目标、RHI非OpenGL绑定、原子cutover与替换条件；`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`登记该路线当前单 renderer cutover为`VERIFIED`，`QQuickWidget`仅为历史comparator |

ADR记录长期选择、被拒绝方案、后果和替换条件，不自动授权实现。首次正式发布前的schema、fixture、example、smoke与v0.1–v0.3 Project兼容政策统一以[ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md)为唯一真实来源；旧Contract中的兼容文字只可作为历史或待supersede开发过渡，不能形成并列政策。

## 7. 文档维护与目录

规则：

1. 新任务先读Context，再按本索引定向读取。
2. 当前状态只更新Context；详细历史与证据留在Contract、Plan和Git。
3. 新增长文档必须在本索引登记。
4. 新增或改变公共API时同步owner module、`__init__.py`、`__all__`、详细Contract、API地图和公共导入测试。
5. 被替代文档显式标注superseded/historical，不继续作为当前路线扩写。
6. README只做项目级最终入口；内部foundation和迁移批次不滚动同步README。

### 外部参考快照

| 文档 | 用途 |
| --- | --- |
| [Google Python Style Guide snapshot](references/google-python-style-guide/SOURCE.md) | 新增或实质修改Python代码的前向风格基线；`AGENTS.md`、Product、Architecture、ADR、Contract和既有owner/API优先。快照更新、lint或formatter接线均须独立任务。 |

```text
docs/
├── PROJECT_CONTEXT.md
├── DOCUMENTATION_INDEX.md
├── PYTHON_PACKAGE_API_MAPS.md
├── product/
├── architecture/
├── adr/
├── core/
├── program/
├── editing/
├── formats/
├── media/
├── export/
├── app/
└── references/
```

未来只有在历史文档显著影响导航时才建立`docs/archive/`；不因单个小功能机械拆分文档。
