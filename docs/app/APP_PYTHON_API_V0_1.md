# Movix App Python API v0.1 地图

## 1. 文档定位

- 状态：当前 `movix.app` 公共 Python 导入面地图。
- 公共导入路径：`movix.app`。
- 当前清单：2026-07-21 的 `movix.app.__init__.__all__`，共 105 个唯一名称。
- 目的：按能力族导航公共类型、函数、Protocol、coordinator、adapter 与测试支持 fake，并指向拥有行为定义的详细契约。

本文不重新定义 Document lifecycle、A/V Preview、Project storage、Core、editing 或 export 行为，也不替代代码和契约测试。本文不是全项目数据结构大全，不记录私有 helper、内部 pending/prepared 状态或 Qt 内部类。

真实来源按以下顺序分工：

| 问题 | 真实来源 |
| --- | --- |
| 当前导出哪些名称 | `src/movix/app/__init__.py` 的 `__all__` |
| 公共行为与不变量 | 对应详细契约和契约测试 |
| 当前实际运行行为 | owner module 代码与测试 |
| 当前阶段状态和下一步 | `docs/PROJECT_CONTEXT.md` |

本地图中的“当前”表示名称已位于公共导入面，不表示相关产品阶段已经全部完成。Batch D1 command-state与D2纯Python Command Router已实现并公开；完整 `DocumentSession`、产品私有export adapter、Qt产品壳和v0.12.2整体仍未完成，阶段结论只以 `PROJECT_CONTEXT.md` 为准。

## 2. 公共导入规则

调用方支持并应优先使用：

```python
from movix.app import DocumentSession, AVPreviewCoordinator
```

规则：

- 只有进入 `movix.app.__init__.py` 且列入 `movix.app.__all__` 的名称，才属于 `movix.app` 公共导入面。
- `movix.app.document_session`、`movix.app.playback` 等 owner module 路径用于实现归属和维护导航，不作为稳定公共导入承诺。
- 公共名称的签名、错误、不变量和状态机由详细契约与契约测试固定；本地图只概括职责并提供入口。
- 新增或改变公共 API 时，必须同步 `__init__.py`、`__all__`、契约测试、本地图和对应详细契约。
- 公开导入不改变依赖方向：`movix.app` 不导入 Qt、PySide6 或 PyAV，也不以 `movix.export` 的具体状态类型作为 app 公共状态。

## 3. 公共 API 能力地图

“稳定性/说明”列使用“当前”“兼容”“测试支持”区分角色；它不是独立的版本承诺。任何 breaking change 仍须先经过战略评审。

### 3.1 Bootstrap / composition（4）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| Linked A/V desktop bootstrap DTO | `LinkedAVBootstrapRequest`, `DesktopBootstrapResult` | `movix.app.bootstrap` | 描述一次 probe/import/link/save 组装输入，以及成功后可编辑 coordinator 与已选实体 identity | [v0.9 阶段计划](../architecture/MOVIX_V2_V0_9_PLAN.md)与 `tests/app/test_desktop_bootstrap.py` | 当前；bootstrap 默认 edit rate 仍为既有 25/1，不等同于产品 `DocumentSession` New |
| Create/import/link bootstrap | `bootstrap_linked_av_project` | `movix.app.bootstrap` | 在暴露 editing coordinator 前完成真实媒体导入、关联 pair 与首次 publication；`None` 表示 dialog cancel | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §1.1、§7 与 `tests/app/test_desktop_bootstrap.py` | 当前 composition helper；不拥有活动 Document lifecycle |
| Open for editing | `open_project_for_editing` | `movix.app.bootstrap` | 通过标准库 storage 加载 Project，并为指定或 main Timeline 创建 editing coordinator | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §1.1、§7 与 `tests/app/test_desktop_bootstrap.py` | 当前 composition helper；不替代 `DocumentSession.open_project()` |

### 3.2 Project snapshot / storage（15）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| Persistent semantic snapshot | `ProjectSnapshot`, `create_project_snapshot` | `movix.app.project_snapshot` | 验证完整 Core Project，生成规范 UTF-8 bytes 与 SHA-256；相等性最终比较完整 bytes | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §6 | 当前不可变值与纯函数；不是第二套 Project schema |
| Load request and candidate | `ProjectLoadRequest`, `LoadedProjectCandidate` | `movix.app.project_storage` | 冻结绝对 source path/operation identity，并返回已解析验证的 Project、observed schema、main Timeline 与 snapshot | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §7、§8.3 | 当前不可变 DTO；candidate 不是 active session |
| Publication request and receipt | `ProjectPublishRequest`, `ProjectPublicationReceipt`, `ProjectPublicationMethod`, `ProjectDurability` | `movix.app.project_storage` | 冻结 snapshot/target/replace intent/operation identity，并以 receipt 描述已提交 target、方法和如实 durability | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §7 | 当前不可变 DTO/枚举；receipt 是端口提交证据，不是 Project truth |
| Structured storage failure | `ProjectStorageError`, `ProjectStorageErrorCode`, `ProjectStorageErrorDetails`, `ProjectStorageDiagnostic`, `ProjectStoragePhase` | `movix.app.project_storage` | 以稳定 code/phase/details/diagnostics 表达`ProjectStoragePort`及其直接storage/bootstrap调用边界的当前结构化错误；DocumentSession已消费并转换该错误，不再向调用方泄漏 | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §7、§12 与 `tests/app/test_project_storage.py` | 当前storage错误边界；完整document-level映射由Document Lifecycle拥有 |
| Storage boundary and adapter | `ProjectStoragePort`, `StandardLibraryProjectStorage` | `movix.app.project_storage` | 定义 load/publish 纯端口，并提供 verified sibling-temp、replace/no-clobber 的标准库实现 | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §7 与 `tests/app/test_project_storage_adapter.py` | 当前 Protocol/平台 adapter；平台文件语义不得进入 Core 或 Qt 业务判断 |

### 3.3 Document lifecycle / child ports（16）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| Active document owner | `DocumentSession` | `movix.app.document_session` | 拥有唯一 active Project、path/source、完整 dirty baseline、editing session、child lifecycle、document operation 与 stale 隔离 | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §4–§9 | 当前；Batch A–C2c 已实现，Qt产品壳与完整DocumentSession仍未完成 |
| Lifecycle projection | `DocumentState`, `DocumentStatus`, `DocumentSourceKind` | `movix.app.document_session` | 投影 document status、session/operation identity、path/source、document/project revision、dirty 与结构化 last error | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §4–§6 | 当前不可变 DTO/枚举；`RECOVERED` 仅建立边界，recovery 流程尚未实现 |
| Document requests and exit choice | `NewProjectRequest`, `OpenProjectRequest`, `SaveAsProjectRequest`, `CloseProjectRequest`, `ExitApplicationRequest`, `ExitExportAction` | `movix.app.document_session` | 冻结 path/replace/discard 等显式 intent；Exit 的 WAIT/CANCEL 只表达非阻塞协作选择 | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §8 | 当前不可变 DTO/枚举；普通 Save 与 continuation 直接使用 `DocumentSession` 方法，不制造空 request DTO |
| Lifecycle errors | `DocumentError`, `DocumentErrorDetails`, `DocumentSessionError`, `DocumentSessionErrorCode` | `movix.app.document_session` | 分离投影中的last error与调用异常；`DocumentSessionError`是DocumentSession公开操作的统一结构化异常出口，code覆盖lifecycle及映射后的storage失败 | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §12 与 `tests/app/test_document_session.py` | 当前统一document错误边界；业务判断使用code而不解析message，storage diagnostics只通过异常链保留 |
| Child lifecycle ports | `DocumentExportLifecyclePort`, `DocumentPreviewLifecyclePort` | `movix.app.document_child_lifecycle` | 让 document close/switch 只依赖 app-owned `has_active_job`/cooperative cancel/close 形状 | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §8.6、§9 | 当前 Protocol；不导入具体 export/preview 状态或 coordinator 类型 |

### 3.4 Timeline editing coordination（2）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| Intent coordination and result | `TimelineEditCoordinator`, `TimelineEditResult` | `movix.app.timeline_editing` | 把纯 UI edit intent 路由到唯一 editing session，重建 ViewModel，并刷新 legacy/正式 A/V preview projection | [Core Python API v0.2](../core/TIMELINE_CORE_PYTHON_API_V0_2.md) §7.4、[A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §12 与 `tests/app/test_timeline_edit_coordinator.py` | 当前；其直接 `save_project()` 是既有非产品路径，产品保存由 `DocumentSession` + storage port 拥有 |

### 3.5 Preview / audio / playback（30）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| A/V transport coordinator | `AVPreviewCoordinator` | `movix.app.av_preview` | 通过纯 clock/device/decoder ports 协调 play/pause/seek/refresh/retry/pump、stale event 与 retry-safe partial close | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §6–§14 | 当前正式 transport 真相；不拥有 timer、Qt 或 PyAV 对象类型 |
| A/V state and status | `AVPreviewState`, `PlaybackStatus`, `VisualStatus`, `PlaybackClockKind`, `AudioDeviceRunState` | `movix.app.playback` | 投影 runtime transport、视觉、master clock、设备、buffer、request/error 与 generation/epoch 状态 | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §4、§6–§11 | 当前不可变 DTO/枚举；不进入 Project JSON、editing history 或 dirty |
| Runtime tuning and clock | `AVPlaybackTuning`, `PlaybackClockPort`, `MonotonicPlaybackClock` | `movix.app.playback` | 固定 transient buffer/sync tuning、clock observation 端口及标准库 monotonic 实现 | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §5、§6、§8–§9、§14 | 当前；tuning 是 runtime 工程默认，不是持久产品数据 |
| Playback worker/device ports | `AudioDevicePort`, `AudioDecoderPort`, `VideoDecoderPort` | `movix.app.playback` | 以纯 Python request/result/observation 边界隔离真实 audio device 与 decoder adapter | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §2、§5 | 当前 Protocol；具体 Qt/PyAV adapter 不属于 `movix.app` 公共 API |
| Requests, buffers and worker events | `AudioDecodeRequest`, `PCMBlock`, `PCMBuffered`, `AudioDeviceObservation`, `AVPreviewFrame`, `PlaybackWorkerFinished`, `PlaybackWorkerKind` | `movix.app.playback` | 携带 generation/epoch/request identity、绝对 PCM output indexes、纯 device observation 与 worker/frame completion | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §4.3、§7–§11 | 当前不可变 DTO/枚举；PCM identity 不表示精确已播放 frame count |
| Structured playback failure | `PlaybackError`, `PlaybackErrorKind`, `PlaybackPortFailure` | `movix.app.playback` | 区分异步状态错误与端口同步异常，并以稳定 kind/code 供 coordinator/UI 投影 | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §10–§11 | 当前；调用方不解析 message |
| Preview audio program resolution | `PreviewAudioResolution`, `PreviewAudioSilenceReason`, `ResolvedPreviewAudioContent`, `ResolvedPreviewAudioSilence`, `ResolvedPreviewOutsideTimeline`, `resolve_preview_audio_at`, `has_future_linked_preview_audio` | `movix.app.preview_audio` | 无媒体 I/O 地解析 visible video 对应的 linked original audio/content/silence/outside，并查询未来节目音频 | [Audio Playback Resolution](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)与 `tests/app/test_preview_audio.py` | 当前纯值/纯函数；不猜测 binding、不执行 decode |
| Legacy silent preview coordination | `PreviewCoordinator` | `movix.app.preview` | 保留 v0.9 单帧静音 preview 的 generation/seek/frame/error 兼容入口 | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §3 与 `tests/app/test_preview_coordinator.py` | 兼容；不是正式 A/V transport 真相，composition root 不得同时驱动两套 transport |

### 3.6 Command-state projection（10）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| Command identity and reason enums | `CommandId`, `CommandReasonCode`, `FocusScope` | `movix.app.command_state` | 固定28个command identity、25个结构化disabled reason和五类content focus scope | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §10 与 `tests/app/test_command_state.py` | 当前纯app公共identity；label、本地化、shortcut与D2 invocation不属于这些enum |
| Interaction and child observations | `SelectionSummary`, `CommandInteractionContext`, `PreviewCommandObservation`, `ExportCommandObservation` | `movix.app.command_state` | 以不可变最小DTO接收app/交互、preview与export truth owner的纯projection | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §10.1、§10.3 | 当前；不携带Qt/PyAV对象，也不导入具体export状态类型；canvas只消费app-owned bool observation |
| Batch command projection | `CommandState`, `CommandStateSnapshot`, `CommandStateCoordinator` | `movix.app.command_state` | 复核Document/Core/editing组合，生成28条规范有序状态，并按执行语义key拥有独立单调`command_revision` | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §10.5–§10.8 与 `tests/app/test_command_state.py` | 当前D1纯projection；不执行命令，执行与stale preflight由D2 `CommandRouter`拥有 |

### 3.7 Command routing（23）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| Result、dialog、effect与dirty/continuation种类 | `CommandResultStatus`, `CommandDialogKind`, `CommandShellEffectKind`, `DocumentDirtyAction`, `CommandContinuationKind` | `movix.app.command_router` | 为命令结果、shell请求、document选择与异步目的地提供稳定类型标识 | [Command Routing](COMMAND_ROUTING_V0_1.md)与 `tests/app/test_command_router.py` | 当前纯Python enum；详细枚举值与合法组合由Command Routing契约拥有 |
| Typed invocation payload | `NewProjectCommandPayload`, `OpenProjectCommandPayload`, `SaveAsCommandPayload`, `CloseProjectCommandPayload`, `ExitApplicationCommandPayload`, `ExportStartCommandPayload`, `CommandDialogCancelledPayload`, `CommandPayload` | `movix.app.command_router` | 表达受校验的dialog返回、dirty选择、export选择与closed payload union | [Command Routing](COMMAND_ROUTING_V0_1.md)与 `tests/app/test_command_router.py` | 当前不可变DTO与类型别名；字段和route适配规则不在本地图重复定义 |
| Invocation、result与结构化输出 | `CommandInvocation`, `CommandOwnerError`, `CommandDialogRequest`, `CommandShellEffect`, `CommandContinuation`, `CommandResult` | `movix.app.command_router` | 在shell与owner边界间传递调用identity、统一错误、dialog/effect、continuation和结果 | [Command Routing](COMMAND_ROUTING_V0_1.md)与 `tests/app/test_command_router.py` | 当前公共消息边界；不泄漏DocumentState、Core结果、preview状态或具体export DTO |
| Fresh owner context boundary | `CommandExportPort`, `CommandRouteContext`, `CommandRouterContextProvider` | `movix.app.command_router` | 提供窄export Protocol及每次fresh resolve所需的组合视图/provider | [Command Routing](COMMAND_ROUTING_V0_1.md)与 `tests/app/test_command_router.py` | 当前纯Python边界；产品私有export adapter与composition root属于后续E阶段 |
| Command dispatch runtime | `CommandRouter` | `movix.app.command_router` | 生成fresh snapshot，执行28条固定route，并推进purpose-bound document continuation | [Command Routing](COMMAND_ROUTING_V0_1.md)与 `tests/app/test_command_router.py` | 当前D2公共runtime；只返回typed shell effect，不直接操作Qt或关闭窗口 |

### 3.8 Fake / test-support API（5）

| Capability | Public symbols | Owner module | Role | Detailed contract | Stability / notes |
| --- | --- | --- | --- | --- | --- |
| Playback fake ports | `FakePlaybackClock`, `FakeAudioDevice`, `FakeAudioDecoder`, `FakeVideoDecoder` | `movix.app.playback_fakes` | 为 generation/epoch、buffer、cancel、failure、retained work 与 close 提供无 Qt/PyAV/线程的确定性端口实现 | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §5、§13 与 `tests/app/test_playback_fakes.py` | 测试支持公共边界；不是产品 runtime 状态真相 |
| Project storage fake | `FakeProjectStorage` | `movix.app.project_storage_fakes` | 提供内存文件、阶段化失败、temp ownership、replace/no-clobber 与 receipt 的确定性 storage 实现 | [Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md) §7、§13 与 `tests/app/test_project_storage.py` | 测试支持公共边界；不模拟宿主文件系统的全部平台差异 |

能力族计数为 `4 + 15 + 16 + 2 + 30 + 10 + 23 + 5 = 105`。维护者应以 `movix.app.__all__` 与本节反向核对；仅在 owner module 中出现不等于已经公开。

## 4. 状态真相与 revision owner

| State / projection | Truth owner | Revision owner | Boundary |
| --- | --- | --- | --- |
| Core `Project` | `movix.core.Project` 是持久工程语义真相 | Core Project 自身没有 app revision；`DocumentSession`观察到实际持久变化后推进 `project_revision` | ViewModel、Qt item、preview/export/fake 都不是 Project 数据源 |
| `ProjectSnapshot` | `movix.app.project_snapshot` 对某一完整持久 Project 语义的规范 bytes 快照 | 无独立 revision；SHA-256 是比较/诊断签名，最终相等性仍比较完整 bytes | 用于 current/baseline dirty 与 publication 验证，不进入 Project JSON |
| `DocumentState.state_revision` | `DocumentSession` 的当前 lifecycle projection | `DocumentSession` 单调拥有；当前实现只覆盖其实际拥有和观察到的 document lifecycle 状态变化 | 不是 Project 内容版本，也不是 `command_revision`；其单独变化不会使command语义stale |
| `DocumentState.project_revision` | `DocumentSession` 对 active Project 持久语义变化的观察 | `DocumentSession` 在接受真实 Project 变化时单调推进；selection/playback/export、Save As 本身不推进 | history cursor 不是完整 document revision 或 dirty 真相 |
| `AVPreviewState` / `generation` / `device_epoch` | `AVPreviewCoordinator` 是正式 runtime transport 真相 | `AVPreviewCoordinator` 分别拥有 plan generation 与 device epoch | 只做 runtime stale 隔离；不进入 Project、document dirty 或 editing history |
| Export state/job revision | `movix.export` 的公开 export coordinator/state 契约 | 由 `movix.export` 自身拥有 | 具体 `ExportState`、`ExportStatus` 等不属于 `movix.app` 公共 API；app 当前只消费 child lifecycle Protocol |
| `CommandStateSnapshot.command_revision` | 唯一应用生命周期内的`CommandStateCoordinator` | coordinator第一次成功projection为0；只在28条状态、session/Project/selection、规范preview mode/requested playing或export target语义key变化时单调推进 | 独立于document revision、preview generation与export progress；D1 snapshot不是执行授权，D2 Router仍执行stale gate与真实owner preflight |

## 5. 明确不公开的实现细节

以下内容均不属于 `movix.app` 公共 API：

- 任何以下划线开头的类型、函数、常量或 helper。
- Document lifecycle 的 `_PendingClose`、`_PendingDocumentSwitch`、`_PreparedActivation`、`_PreparedSave` 及其他 `_Prepared*` / private step、origin、destination 类型。
- storage、preview、playback 和 bootstrap 中的内部 normalization、validation、candidate preparation、temp publication 或 close-progress helper。
- Qt adapters、`QWidget`、`QAction`、`QObject`、PySide6/PyAV 对象和 composition root 内部类。
- `movix.export` 的具体 coordinator/state/status/progress/receipt 类型；它们由 `movix.export` 自己公开和拥有。
- Command Router的private route enum/table、fresh projection、continuation record/registry、error mapper、payload validator及其他内部helper。
- owner module 中未被 `movix.app.__all__` 导出的名称，即使测试或实现当前能够通过内部路径导入。

`FakeProjectStorage`、`FakePlaybackClock`、`FakeAudioDevice`、`FakeAudioDecoder` 和 `FakeVideoDecoder` 是有意公开的测试支持边界，但它们不拥有产品状态，也不能作为真实文件系统、设备、decoder 或 UI 行为的最终真相。

## 6. 当前 Command Router 公共边界

Batch D2b2d3已完成完整Router审计，23项Router API已一次性公开；`movix.app.__all__`当前为105个唯一名称，`CommandRouter`可从`movix.app`导入。28条route与DOCUMENT_SWITCH、CLOSE_PROJECT、EXIT_APPLICATION三类document continuation已有最终纯Python行为，Router内部没有`NotImplementedError` checkpoint。

当前公共边界继续保持：

1. snapshot只表达调用方观察到的纯projection，不是执行授权或Project副本；
2. identity通过后仍从DocumentSession、Core、editing、preview和export真实owner重新preflight；
3. `document_revision`只用于关联/诊断，不因其单独变化误判stale；
4. Qt只消费snapshot并发送纯invocation，不把QAction/QWidget状态变成业务真相；
5. 具体`movix.export`状态类型继续不进入`movix.app`公共导入面；产品私有export adapter、Qt QAction/dialog/focus adapter、composition root与shell effect实际执行属于后续E阶段。

## 7. API 演进检查清单

新增、重命名、删除或改变 `movix.app` 公共 API 前，依次检查：

1. 用 `rg` 搜索 `src`、`tests`、`docs` 中已有相同或相近概念，避免重复定义。
2. 明确该能力是否真的需要公开；只服务单一实现的 helper 留在 owner module 内部。
3. 明确 owner module 与依赖方向；不得创建 `utils.py`、`helpers.py`、`common.py` 等模糊模块。
4. 固定不可变性、字段/参数校验、默认值、相等性、错误 code 与 stale/identity 不变量。
5. 需要公开时同步 `movix.app.__init__.py` 的显式 import 与 `__all__`。
6. 添加或更新对应契约测试，并验证公共导入路径 `from movix.app import X`。
7. 更新本 API 地图与拥有详细行为的契约；不要把全部行为复制进本地图。
8. 只有阶段能力或下一步发生变化时才更新 `PROJECT_CONTEXT.md`，不把 API 清单流水账写入短上下文。
9. breaking change、模块依赖反转或长期契约变化必须先进入战略评审，不得借内部重构静默实施。
