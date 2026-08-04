# Movix App Python API v0.1 地图

## 1. 文档定位

- 状态：当前 `movix.app` 公共 Python 导入面导航。
- 公共入口：`from movix.app import ...`。
- 当前清单：`src/movix/app/__init__.py` 的132个唯一名称；下述能力族中每个名称恰好出现一次。
- 非目标：不重复定义 DTO 字段、枚举矩阵、状态机、revision、错误或 continuation 语义。

代码 `__all__` 是名称 oracle；行为由 owner module、详细 Contract 与契约测试共同固定。Qt 私有 dialog 和其他以下划线开头的实现细节不属于本公共面。

## 2. 公共 API 能力地图

### 2.1 ProjectSession 与 publication（17）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.project_session` | `DocumentSourceKind`, `ProjectSession`, `ProjectSessionError`, `ProjectSessionErrorCode`, `ProjectSessionObservation`, `ProjectSessionOperationResult`, `ProjectSessionOperationStatus`, `ProjectSessionState`, `ProjectSessionStatus` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/app/test_project_session_foundation.py` |
| `movix.app.project_storage` | `ProjectDurability`, `ProjectPublicationMethod`, `ProjectPublicationReceipt`, `ProjectStorageDiagnostic`, `ProjectStorageError`, `ProjectStorageErrorCode`, `ProjectStorageErrorDetails`, `ProjectStoragePhase` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/app/test_prepared_project_storage_foundation.py` |

### 2.2 Workspace lifecycle（47）

Owner module：`movix.app.workspace`。

| 能力 | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| owner、状态与 operation | `Workspace`, `WorkspaceState`, `WorkspaceStatus`, `WorkspaceOperationState`, `WorkspaceOperationKind`, `WorkspaceOperationPhase`, `WorkspaceOperationError`, `WorkspaceOperationErrorCode`, `ExportSlotState`, `ExportSlotStatus`, `ProjectTabState`, `ProjectTabStatus` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/app/test_workspace_native_cutover.py` |
| typed requests | `NewWorkspaceProjectRequest`, `OpenWorkspaceProjectRequest`, `OpenRecentProjectRequest`, `SaveWorkspaceProjectRequest`, `SaveWorkspaceProjectAsRequest`, `SwitchCurrentTabRequest`, `ReorderProjectTabsRequest`, `CloseProjectTabRequest`, `ExitWorkspaceRequest`, `ContinueWorkspaceLifecycleRequest` | 同上 |
| lifecycle result / continuation | `WorkspaceLifecycleDecision`, `WorkspaceLifecycleResult`, `WorkspaceLifecycleResultStatus`, `WorkspaceLifecyclePendingKind`, `WorkspaceLifecycleContinuation`, `WorkspaceLifecycleContinuationKind` | 同上 |
| migration / Close decision | `LegacyMigrationDecision`, `LegacyTimelineObservation`, `CloseDirtyDecision`, `CloseTaskDecision`, `CloseTaskAction` | 同上 |
| aggregate Exit observation / delivery | `ExitTabDecision`, `ExitLifecycleDependencyAction`, `ExitTaskKind`, `ExitTaskPhase`, `ExitTaskAction`, `ExitLifecycleDependencyObservation`, `ExitTaskObservation`, `ExitTabObservation`, `ExitAggregateDecision`, `ExitLifecycleDelivery` | 同上 §12，测试向量 63、70–74、78–89 |
| aggregate Exit plan | `ExitTabPlanItem`, `ExitLifecycleDependencyPlanItem`, `ExitTaskPlanItem`, `ExitWorkspacePlan` | 同上 §12，`tests/app/test_workspace_native_cutover.py`、`tests/ui/test_qt_workspace_window.py` |

### 2.3 Workspace command state / routing（31）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.workspace_commands` | `CommandId`, `CommandReasonCode`, `FocusScope`, `SelectionSummary`, `CommandInteractionContext`, `PreviewCommandObservation`, `ExportCommandObservation`, `CommandState`, `CommandStateSnapshot`, `WorkspaceCommandStateSnapshot`, `CommandResultStatus`, `CommandDialogKind`, `CommandShellEffectKind`, `ExportStartCommandPayload`, `CommandDialogCancelledPayload`, `CommandOwnerError`, `CommandDialogRequest`, `CommandShellEffect`, `WorkspaceCommandPendingKind`, `WorkspaceCommandPending`, `WorkspaceCommandScope`, `WorkspaceCommandTarget`, `WorkspaceCommandInvocation`, `WorkspaceCommandOrigin`, `WorkspaceCommandContinuation`, `WorkspaceCommandResult`, `WorkspaceCommandRejectionCode`, `WorkspaceCommandRejection`, `WorkspaceContinuationRejectionCode`, `WorkspaceContinuationRejection`, `WorkspaceCommandRouter` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) §12.1、§13.2，`tests/app/test_workspace_commands.py`、`tests/app/test_workspace_native_cutover.py` |

### 2.4 Project editing coordination（1）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.timeline_editing` | `TimelineEditCoordinator` | [Project Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)，`tests/app/test_workspace_native_cutover.py` |

### 2.5 Preview / audio / playback（30）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.av_preview` | `AVPreviewCoordinator` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) |
| `movix.app.playback` | `AVPlaybackTuning`, `AVPreviewFrame`, `AVPreviewState`, `AudioDecodeRequest`, `AudioDecoderPort`, `AudioDeviceObservation`, `AudioDevicePort`, `AudioDeviceRunState`, `MonotonicPlaybackClock`, `PCMBlock`, `PCMBuffered`, `PlaybackClockKind`, `PlaybackClockPort`, `PlaybackError`, `PlaybackErrorKind`, `PlaybackPortFailure`, `PlaybackStatus`, `PlaybackWorkerFinished`, `PlaybackWorkerKind`, `VideoDecoderPort`, `VisualStatus` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_audio_playback_vectors.py` |
| `movix.app.preview_audio` | `PreviewAudioResolution`, `PreviewAudioSilenceReason`, `ResolvedPreviewAudioContent`, `ResolvedPreviewAudioSilence`, `ResolvedPreviewOutsideTimeline`, `has_future_linked_preview_audio`, `resolve_preview_audio_at` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_preview_audio.py` |
| `movix.app.preview` | `PreviewCoordinator` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_preview_coordinator.py` |

### 2.6 Child lifecycle ports（2）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.document_child_lifecycle` | `DocumentExportLifecyclePort`, `DocumentPreviewLifecyclePort` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |

两个现有公共Protocol保留代码中的`Document`前缀；名称本身不恢复旧`DocumentSession` authority，也不建立兼容Router、fallback或第二lifecycle owner。

### 2.7 Deterministic playback fakes（4）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.playback_fakes` | `FakeAudioDecoder`, `FakeAudioDevice`, `FakePlaybackClock`, `FakeVideoDecoder` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，playback 契约测试 |

能力族计数为 `17 + 47 + 31 + 1 + 30 + 2 + 4 = 132`。只有 owner module 中存在但未进入 `movix.app.__all__` 的名称仍是私有实现，不得从本地图推断为公共 API。

## 3. 公开边界说明

- `ProjectSession`是每标签Project、history、saved baseline、dirty、Project revision与commit的唯一owner。
- `Workspace`是Project tab、canonical path registry/reservation、lifecycle operation、aggregate Exit与global Export lease的唯一owner。
- `WorkspaceCommandRouter`是当前产品唯一command Router，只拥有command invocation、projection与outer continuation correlation；不复制Project、history、Exit或Export job truth。
- command-state恰好10项公共名称；registry与application projection owner保持`movix.app.workspace_commands`私有，`CommandStateCoordinator`不公开。
- aggregate Exit 公共 DTO family 供 Qt 从 `movix.app` 根入口消费；Qt 不应从 owner module 私有路径导入。
- `_WorkspaceExitDialog` 是 Qt 私有产品 adapter，不进入 `movix.ui.qt.__all__` 或本地图。
- 当前per-tab Export runtime与global lease已经接入产品，但`_WorkspaceExportRuntime`、runtime registry、command projection owner和Export具体状态均保持私有或由`movix.export`拥有，不进入`movix.app.__all__`；AI/media真实task runtime observation仍未因本地图而宣称完成。

## 4. 演进检查

公共名称新增、删除、重命名或改变时，应同步核对 owner module、package root 显式导入、`__all__`、详细 Contract、契约测试与两级 API Map。阶段状态仅在真实阶段能力变化时更新 `docs/PROJECT_CONTEXT.md`。
