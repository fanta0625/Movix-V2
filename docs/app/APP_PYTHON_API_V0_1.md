# Movix App Python API v0.1 地图

## 1. 文档定位

- 状态：当前 `movix.app` 公共 Python 导入面导航。
- 公共入口：`from movix.app import ...`。
- 当前清单：`src/movix/app/__init__.py` 的显式导出名称（以代码 `__all__` 为 oracle；数量从代码读取，不在本文手工同步）；下述能力族中每个名称恰好出现一次。
- 非目标：不重复定义 DTO 字段、枚举矩阵、状态机、revision、错误或 continuation 语义。

代码 `__all__` 是名称 oracle；行为由 owner module、详细 Contract 与契约测试共同固定。Qt 私有 dialog 和其他以下划线开头的实现细节不属于本公共面。

## 2. 公共 API 能力地图

| Owner module | 当前公共名称 | Contract / 测试 |
| --- | --- | --- |
| `movix.app.magnetic` | `plan_magnetic_insert` | [Workspace Lifecycle / Command Delegation 当前 Timeline 拖动放置补充](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/app/test_composite_magnetic_and_trim.py` |


### 2.1 ProjectSession 与 publication（17）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.project_session` | `DocumentSourceKind`, `ProjectSession`, `ProjectSessionError`, `ProjectSessionErrorCode`, `ProjectSessionObservation`, `ProjectSessionOperationResult`, `ProjectSessionOperationStatus`, `ProjectSessionState`, `ProjectSessionStatus` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/app/test_project_session_foundation.py` |
| `movix.app.project_storage` | `ProjectDurability`, `ProjectPublicationMethod`, `ProjectPublicationReceipt`, `ProjectStorageDiagnostic`, `ProjectStorageError`, `ProjectStorageErrorCode`, `ProjectStorageErrorDetails`, `ProjectStoragePhase` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/app/test_prepared_project_storage_foundation.py` |

### 2.2 Workspace lifecycle（45）

Owner module：`movix.app.workspace`。

| 能力 | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| owner、状态与 operation | `Workspace`, `WorkspaceState`, `WorkspaceStatus`, `WorkspaceOperationState`, `WorkspaceOperationKind`, `WorkspaceOperationPhase`, `WorkspaceOperationError`, `WorkspaceOperationErrorCode`, `ExportSlotState`, `ExportSlotStatus`, `ProjectTabState`, `ProjectTabStatus` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/app/test_workspace_native_cutover.py` |
| typed requests | `NewWorkspaceProjectRequest`, `OpenWorkspaceProjectRequest`, `OpenRecentProjectRequest`, `SaveWorkspaceProjectRequest`, `SaveWorkspaceProjectAsRequest`, `SwitchCurrentTabRequest`, `ReorderProjectTabsRequest`, `CloseProjectTabRequest`, `ExitWorkspaceRequest`, `ContinueWorkspaceLifecycleRequest`, `RestoreRecoveredProjectRequest` | 同上；恢复请求另见 [Project Recovery](PROJECT_RECOVERY_V0_3.md) |
| lifecycle result / continuation | `WorkspaceLifecycleDecision`, `WorkspaceLifecycleResult`, `WorkspaceLifecycleResultStatus`, `WorkspaceLifecyclePendingKind`, `WorkspaceLifecycleContinuation`, `WorkspaceLifecycleContinuationKind` | 同上 |
| Close decision | `CloseDirtyDecision`, `CloseTaskDecision`, `CloseTaskAction` | 同上 |
| aggregate Exit observation / delivery | `ExitTabDecision`, `ExitLifecycleDependencyAction`, `ExitTaskKind`, `ExitTaskPhase`, `ExitTaskAction`, `ExitLifecycleDependencyObservation`, `ExitTaskObservation`, `ExitTabObservation`, `ExitAggregateDecision`, `ExitLifecycleDelivery` | 同上 §12，测试向量 63、70–74、78–89 |
| aggregate Exit plan | `ExitTabPlanItem`, `ExitLifecycleDependencyPlanItem`, `ExitTaskPlanItem`, `ExitWorkspacePlan` | 同上 §12，`tests/app/test_workspace_native_cutover.py`、`tests/ui/test_qt_workspace_window.py` |

### 2.3 Workspace command state / routing（46）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.workspace_commands` | `AddMarkerCommandPayload`, `AddTimelineTransitionCommandPayload`, `DeleteTimelineTransitionCommandPayload`, `UpdateTimelineTransitionCommandPayload`, `AddTrackCommandPayload`, `AppendCommandPayload`, `DeleteMarkerCommandPayload`, `InsertCommandPayload`, `MoveMarkerCommandPayload`, `OverwriteCommandPayload`, `PlaceCommandPayload`, `place_payload_from_drop_plan`, `RecolorMarkerCommandPayload`, `RenameMarkerCommandPayload`, `CommandId`, `CommandReasonCode`, `FocusScope`, `SelectionSummary`, `CommandInteractionContext`, `PreviewCommandObservation`, `ExportCommandObservation`, `CommandState`, `CommandStateSnapshot`, `WorkspaceCommandStateSnapshot`, `CommandResultStatus`, `CommandDialogKind`, `CommandShellEffectKind`, `ExportStartCommandPayload`, `MediaImportConfirmation`, `MediaRelinkConfirmation`, `MediaRemoveAssetConfirmation`, `MediaCreateBinCommandPayload`, `MediaRenameBinCommandPayload`, `MediaDeleteBinCommandPayload`, `MediaMoveAssetsCommandPayload`, `MediaSetAssetMetadataCommandPayload`, `MediaReplaceConfirmation`, `MediaStreamReselectConfirmation`, `RemoveTrackCommandPayload`, `RenameTrackCommandPayload`, `ReorderTrackCommandPayload`, `SetTrackLockCommandPayload`, `SetTrackMuteCommandPayload`, `SetTrackSoloCommandPayload`, `SetTrackSyncLockCommandPayload`, `SetClipMuteCommandPayload`, `SetAudioMixCommandPayload`, `SetClipAudioFadeCommandPayload`, `SetClipBlendModeCommandPayload`, `SetClipMirrorCommandPayload`, `SetClipLutCommandPayload`, `SetClipOpacityCommandPayload`, `SetClipTransformCommandPayload`, `SetClipsTransformCommandPayload`, `BatchClipKeyframeCommand`, `BatchClipTransformCommand`, `AddClipKeyframeCommandPayload`, `ApplyClipAnimationPresetCommandPayload`, `UpdateClipKeyframeCommandPayload`, `MoveClipKeyframeCommandPayload`, `SetClipKeyframeInterpolationCommandPayload`, `RemoveClipKeyframeCommandPayload`, `ResetClipCompositingCommandPayload`, `AddClipEffectCommandPayload`, `SetClipEffectParamsCommandPayload`, `SetClipEffectRangeCommandPayload`, `SetClipEffectEnabledCommandPayload`, `MoveClipEffectCommandPayload`, `SetClipEffectMaskCommandPayload`, `RemoveClipEffectMaskCommandPayload`, `ResetClipEffectMaskCommandPayload`, `ResetClipEffectCommandPayload`, `RemoveClipEffectCommandPayload`, `PasteClipsCommandPayload`, `SetMainMediaTrackCommandPayload`, `CommandDialogCancelledPayload`, `CommandOwnerError`, `CommandDialogRequest`, `CommandShellEffect`, `WorkspaceCommandPendingKind`, `WorkspaceCommandPending`, `WorkspaceCommandScope`, `WorkspaceCommandTarget`, `WorkspaceCommandInvocation`, `WorkspaceCommandOrigin`, `WorkspaceCommandContinuation`, `WorkspaceCommandResult`, `WorkspaceCommandRejectionCode`, `WorkspaceCommandRejection`, `WorkspaceContinuationRejectionCode`, `WorkspaceContinuationRejection`, `WorkspaceCommandRouter` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) §12.1、§13.2、§28.10，`tests/app/test_workspace_commands.py`、`tests/app/test_clip_keyframe_commands.py`、`tests/app/test_clip_blend_mode_commands.py`、`tests/app/test_workspace_native_cutover.py`、`tests/app/test_timeline_append.py`、`tests/app/test_media_drop_plan.py`、`tests/app/test_sequence_marker_commands.py`、`tests/app/test_timeline_overwrite.py`、`tests/app/test_media_relink_product.py`、`tests/app/test_media_replace_product.py`、`tests/app/test_media_reselect_product.py` |

### 2.4 Project editing coordination（1）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.timeline_editing` | `TimelineEditCoordinator` | [Project Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)，`tests/app/test_workspace_native_cutover.py` |

### 2.5 Preview / audio / playback / media planning（49）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.av_preview` | `AVPreviewCoordinator` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) |
| `movix.app.preview_quality` | `AutoPreviewQualityController`, `AutoPreviewQualityTuning`, `PREVIEW_RASTER_SCALES`, `PREVIEW_RASTER_TIERS`, `PreviewDisplayCost`, `PreviewQualityChoice`, `auto_base_raster_scale`, `canvas_display_raster_size`, `preview_display_raster_size`, `resolve_preview_raster_scale` | [Effects / Compositing Contract §7.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、[A/V Preview §4.4](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_preview_quality.py`、`tests/app/test_av_preview_quality.py`、`tests/ui/test_qt_preview_quality_semantic.py` |
| `movix.app.playback` | `AVPlaybackTuning`, `AVPreviewFrame`, `AVPreviewState`, `PreviewDecodeSource`, `AudioDecodeContribution`, `AudioDecodeRequest`, `AudioDecoderPort`, `AudioDeviceObservation`, `AudioDevicePort`, `AudioDeviceRunState`, `MonotonicPlaybackClock`, `PCMBlock`, `PCMBuffered`, `PlaybackClockKind`, `PlaybackClockPort`, `PlaybackError`, `PlaybackErrorKind`, `PlaybackPortFailure`, `PlaybackStatus`, `PlaybackWorkerFinished`, `PlaybackWorkerKind`, `VideoDecoderPort`, `VisualStatus` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_audio_playback_vectors.py` |
| `movix.app.preview_audio` | `PreviewAudioResolution`, `PreviewAudioSilenceReason`, `ResolvedPreviewAudioContent`, `ResolvedPreviewAudioMix`, `ResolvedPreviewAudioSilence`, `ResolvedPreviewOutsideTimeline`, `has_future_preview_audio`, `resolve_preview_audio_at` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_preview_audio.py` |
| `movix.app.voiceover` | `VOICEOVER_WAV_SAMPLE_WIDTH`, `VoiceoverAdmission`, `VoiceoverAudioReader`, `VoiceoverCandidate`, `VoiceoverCapturePort`, `VoiceoverCommitRequest`, `VoiceoverDevice`, `VoiceoverFormat`, `VoiceoverObservation`, `VoiceoverOwner`, `VoiceoverPhase`, `VoiceoverPlacement`, `VoiceoverRecorder`, `VoiceoverRecordingError`, `admit_voiceover_audio`, `plan_voiceover_placement` | [Voiceover Recording](../media/VOICEOVER_RECORDING_V0_1.md)，`tests/app/test_voiceover_recording.py`、`tests/ui/test_qt_voiceover_semantic.py` |
| `movix.app.media_favorites` | `MediaFavoritesOwner`, `MediaFavoritesStatus` | [Media Favorites](../media/MEDIA_FAVORITES_V0_1.md)，`tests/app/test_media_favorites.py`、`tests/ui/test_media_favorites_semantic.py` |
| `movix.app.cover_frame` | `COVER_FRAME_STORE_SCHEMA`, `CoverFrameError`, `CoverFrameErrorCode`, `CoverFrameImage`, `CoverFrameState`, `CoverFrameStore`, `CoverFrameView`, `build_sequence_cover_frame`, `default_cover_frame_store`, `evaluate_cover_frame`, `publish_cover_frame_image`, `read_cover_frame_image` | [Export Coordination §9.1](../export/EXPORT_COORDINATION_V0_1.md)、[Project JSON v0.15](../formats/PROJECT_JSON_V0_15.md)，`tests/app/test_cover_frame.py`、`tests/ui/test_qt_cover_frame_semantic.py` |
| `movix.app.monitor_draft` | `MonitorAudioFadeDraft`, `MonitorAudioLevelDraft`, `MonitorClipTransformDraft`, `MonitorDraft`, `MonitorEffectDraft`, `MonitorGraphicsDraft`, `MonitorVideoParameterDraft`, `MonitorVideoTransformSetDraft` | [Effects Contract §7.4](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#74-会话级-monitor-parameter-draft2026-10-28-交付)、[A/V Preview §27.6](AV_PREVIEW_COORDINATION_V0_1.md#276-会话级-monitor-parameter-draft2026-10-28-交付)、[Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md)，`tests/app/test_monitor_draft.py` |
| `movix.app.preview` | `PreviewCoordinator` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_preview_coordinator.py` |
| `movix.app.preview_identity` | `same_preview_compositing_inputs`, `same_preview_decode_continuation` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，`tests/app/test_preview_identity.py` |
| `movix.app.media_observation_planning` | `MediaObservationBatchPlan`, `build_media_observation_batch_plan` | [Program Consumer Preflight / Adapters](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/app/test_preview_program_preflight_adapter.py` |
| `movix.app.media_relink` | `MediaRelinkCheck`, `MediaRelinkReasonCode`, `evaluate_media_relink_candidate` | [Media Baseline](../media/EXPECTED_MEDIA_BASELINE_V0_1.md) §18，`tests/app/test_media_relink_product.py` |
| `movix.app.media_replace` | `MediaReplaceCheck`, `MediaReplaceReasonCode`, `evaluate_media_replace_candidate` | [Media Baseline](../media/EXPECTED_MEDIA_BASELINE_V0_1.md) §18，`tests/app/test_media_replace_product.py` |
| `movix.app.media_validation` | `MediaValidationDecision`, `MediaValidationDecisionCode`, `MediaValidationUpdate`, `MediaValidationWork`, `apply_media_validation_update`, `build_media_validation_requests`, `build_media_validation_work`, `evaluate_media_validation_delivery`, `media_validation_candidate_is_admissible`, `media_validation_failure_update`, `media_validation_retry_work`, `media_validation_work` | [Media Probe / Import §9](../media/MEDIA_PROBE_IMPORT_V0_1.md#9-临时素材与后台完整校验2026-11-04-交付)，`tests/app/test_media_validation.py` |
| `movix.app.media_reselect` | `MediaStreamReselectCheck`, `MediaStreamReselectReasonCode`, `MediaStreamSelection`, `evaluate_media_stream_reselect_candidate` | [Media Baseline](../media/EXPECTED_MEDIA_BASELINE_V0_1.md) §18，`tests/app/test_media_reselect_product.py` |
| `movix.app.media_removal` | `MediaAssetRemovalCheck`, `MediaAssetRemovalReasonCode`, `MediaAssetRemovalReference`, `evaluate_media_asset_removal` | [Media Asset Management](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) §13.1 / `OPEN-015`，`tests/app/test_media_remove_asset_product.py` |
| `movix.app.proxy_policy` | `ProxyPolicyOwner`, `ProxyPolicyChange`, `ProxyPolicySnapshot`, `ProxySourceContext`, `proxy_context_from_stream_facts`, `DEFAULT_MAX_TRACKED_PROXY_POLICY_ENTRIES` | [优化计划 §19](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#19-通用代理触发策略2026-11-08-交付)，`tests/app/test_proxy_policy_owner.py`、`tests/ui/test_qt_proxy_policy_semantic.py` |
| `movix.app.proxy_feedback` | `ProxyPlaybackFeedbackObserver`, `ProxyPlaybackSample`, `ProxyFeedbackTuning`, `ProxyFeedbackTrigger`, `ProxySampleKind`, `DEFAULT_PROXY_FEEDBACK_TUNING`, `DEFAULT_MAX_TRACKED_PROXY_SOURCES` | [优化计划 §19.3](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#19-通用代理触发策略2026-11-08-交付)，`tests/app/test_proxy_feedback.py` |
| `movix.app.proxy_generation` | `ProxyGenerationScheduler`, `ProxyGenerationRequest`, `ProxyWorkState`, `ProxyWorkStatus`, `DEFAULT_MAX_ACTIVE_PROXY_GENERATIONS` | [优化计划 §19.5](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#19-通用代理触发策略2026-11-08-交付)，`tests/app/test_proxy_generation.py` |
| `movix.app.media_bins` | `MediaBinDeletionCheck`, `MediaBinDeletionImpact`, `MediaBinDeletionReasonCode`, `evaluate_media_bin_deletion` | [Media Bins and Asset Metadata](../media/MEDIA_BINS_AND_ASSET_METADATA_V0_1.md) §4、§8，`tests/app/test_media_bins_product.py` |

### 2.9 Per-tab source patch / track target session（10）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.target_patch` | `MediaDragIdentity`, `MediaDropEvaluation`, `MediaDropNewTrack`, `MediaDropPlan`, `PatchComponent`, `SourceAvailability`, `SourceComponent`, `SourcePatch`, `TargetPatchBlocker`, `TargetPatchBlockerCode`, `TargetPatchEvaluation`, `TargetPatchSession`, `TargetTrackView`, `TrackTargetState`, `media_drag_identity`, `resolve_media_drop_plan`, `target_track_views` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) §28、§28.10、§28.13，`tests/app/test_target_patch.py`、`tests/app/test_media_drop_plan.py`，`tests/ui/test_qt_source_patch_track_target_semantic.py`、`tests/ui/test_qt_media_panel_drop_semantic.py` |
| `movix.app.placement` | `AudioSelectionState`, `PLACEMENT_FRAME_SIZE_OUT_OF_RANGE`, `PLACEMENT_SOURCE_DISPLAY_SIZE_UNKNOWN`, `PlacementPlan`, `PlacementRequest`, `build_placement_plan`, `observed_video_display_extent`, `placement_audio_selection`, `placement_video_display_extent`, `placement_video_transform`, `plan_source_placement`, `plan_source_placement_request`, `presentation_ranges_for_asset`, `resolve_placement_plan`, `resolved_placement_window`, `single_placement_target`, `stable_audio_candidates`, `validate_audio_request`, `validate_video_request` | [Effects Contract §3.4.1](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#341-放置时-frame-size-默认set-to-frame-size2026-11-04-交付)，`tests/app/test_composite_placement_plan.py`、`tests/app/test_composite_placement_session.py`、`tests/app/test_placement_frame_size.py` |

每个目标/补丁状态对象都是当前标签的 session-only 值，不进入 Project JSON、history、dirty 或 revision，也不建立第二 Project command bus。`TargetPatchSession` 由每个 Workspace 标签的 Source runtime 唯一拥有。

### 2.9A Per-tab record range / 三点四点计划（6）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.record_range` | `RecordPointPlan`, `RecordRange`, `RecordRangeBlocker`, `RecordRangeBlockerCode`, `RecordRangeSession`, `plan_record_points` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) §28.11，`tests/app/test_record_range.py`，`tests/ui/test_qt_source_record_inout_semantic.py` |
| `movix.app.source_playback` | `SourceAudioSegment`, `SourceAudioWindow`, `SourcePlaybackCoordinator`, `SourcePlaybackState` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) §28.20、§28.21、[A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md) §6、§11，`tests/app/test_source_playback.py`、`tests/ui/test_source_monitor_audio_semantic.py` |

Record range 与三点/四点计划都是当前标签 session-only 值，不进入 Project JSON、history、dirty 或 revision；`RecordRangeSession` 由每个 Workspace 标签的 Program preview runtime 唯一拥有，`plan_record_points` 保持纯计算职责。

### 2.10 Child lifecycle ports（2）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.document_child_lifecycle` | `DocumentExportLifecyclePort`, `DocumentPreviewLifecyclePort` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |

两个现有公共Protocol保留代码中的`Document`前缀；名称本身不恢复旧`DocumentSession` authority，也不建立兼容Router、fallback或第二lifecycle owner。

### 2.11 Deterministic playback fakes（4）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.playback_fakes` | `FakeAudioDecoder`, `FakeAudioDevice`, `FakePlaybackClock`, `FakeVideoDecoder` | [A/V Preview](AV_PREVIEW_COORDINATION_V0_1.md)，playback 契约测试 |

### 2.12 Preview Program preflight（2）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.preview_preflight` | `PreviewProgramPreflightResult`, `evaluate_preview_program_preflight` | [Program Consumer Preflight / Adapters](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/app/test_preview_program_preflight_adapter.py` |

能力族标题中的历史计数与上述表格曾有意保持为各批次当时的基线，不逐行重算；当前公开名称总数以代码 `movix.app.__all__`（当前 283 项）与 `docs/PYTHON_PACKAGE_API_MAPS.md` 为准。只有 owner module 中存在但未进入 `movix.app.__all__` 的名称仍是私有实现，不得从本地图推断为公共 API。

### 2.13 Clip copy cache / Paste & Duplicate planning 与转场 admission（18）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.clip_animation_presets` | `CLIP_ANIMATION_PRESET_DEFAULT_FRAMES`, `ClipAnimationPreset`, `ClipAnimationPresetPlan`, `plan_clip_animation_preset` | [Effects / Compositing Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) §3.7.3，`tests/app/test_workspace_commands.py`、`tests/ui/test_qt_unicut_parameter_entries_semantic.py`；展开结果经`movix.editing.AddClipKeyframesEdit` 一次原子提交 |
| `movix.app.clip_copy` | `ClipCopyCapture`, `ClipCopyEntry`, `ClipPasteKind`, `ClipPastePlan`, `capture_clip_copy`, `paste_edit_for_plan`, `plan_clip_duplicate`, `plan_clip_paste` | [Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) §30、[Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md) §19，`tests/app/test_clip_copy_paste.py`、`tests/ui/test_qt_clip_clipboard_semantic.py`、`tests/export/test_clip_copy_export_backend.py` |
| `movix.app.clip_copy_admission` | `ClipPasteAdmission`, `ClipPasteAdmissionDelivery`, `ClipPasteAdmissionFailure`, `ClipPasteAdmissionLifecycle`, `ClipPasteAdmissionRequest`, `ClipPasteAdmissionRunner`, `begin_clip_paste_admission`, `clip_paste_observation_scope`, `prepare_clip_paste_admission`, `transition_media_revisions` | 同上 §30；`tests/app/test_clip_copy_admission.py`（成功、媒体变化、decode 失败、取消、迟到结果、stale 与整组零副作用）、`tests/ui/test_qt_clip_clipboard_semantic.py` |

copy cache 与 Paste/Duplicate 计划都属于当前标签的 session-only 值，不进入 Project JSON、history、dirty 或 revision；`ClipCopyCapture` 记录来源 session/project/sequence/timeline 身份，跨标签与跨工程粘贴因此在规划层就被结构化拒绝。`ClipPastePlan` 冻结新 identity 与落地轨，`paste_edit_for_plan` 是 admission 与提交共用的唯一 operation，`ClipPasteAdmission*` 只编排既有 `MediaObservationOwner` 与 `TransitionHandleOwner`，不新增第二套观察、解码或提交 owner。

### 2.14 Project recovery（16）

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.project_recovery` | `ProjectRecoveryOwner`, `ProjectRecoveryPolicy`, `ProjectRecoveryState`, `RecoveryCandidate`, `RecoveryCandidateContent`, `RecoveryCandidateGroup`, `RecoveryCandidateState`, `RecoveryCleanupEntry`, `RecoveryCleanupOutcome`, `RecoveryCleanupReport`, `RecoveryIssueCode`, `RecoveryProtection`, `RecoveryProtectionState`, `RecoverySource`, `RecoveryUsage`, `default_project_recovery_root` | [Project Recovery](PROJECT_RECOVERY_V0_3.md)，`tests/app/test_project_recovery_store.py`、`tests/app/test_project_recovery_owner.py`、`tests/app/test_project_recovery_identity.py`、`tests/app/test_project_recovery_retention.py`、`tests/ui/test_project_recovery_semantic.py`、`tests/app/test_project_recovery_crash_restart.py` |

恢复 owner 是 application-global 单实例：它拥有候选调度、目录/manifest、保留与清理，以及恢复内容交付；它不拥有 Project、history、dirty、revision 或 Save，只消费 `ProjectSession` 的不可变持久事实与不可变捕获。`RecoveryCandidate`/`RecoveryProtection` 是只读投影，Widget 不得据此反推 Project 状态。`RecoverySource` 是候选来源链的唯一身份（Core `project_id` + 起始文档 kind 与绝对路径 + 可选持久 `lineage` token，`document_identity` 暴露不含 token 的文档身份）；分组、生命周期标记、Save 覆盖与 `cleanup_source` 只用它，不用名称、路径片段或 Core ID 单独判定。恢复请求 `RestoreRecoveredProjectRequest` 属于 §2.2 Workspace lifecycle。

### 2.15 Title/Graphics 命令 payload 与文字样式预设

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.graphics_commands` | `AddGraphicsTrackCommandPayload`, `AddGraphicsObjectCommandPayload`, `SetGraphicsObjectCommandPayload`, `SetGraphicsFadeCommandPayload`, `SetGraphicsTextAnimationCommandPayload`, `MoveGraphicsObjectCommandPayload`, `TrimGraphicsObjectCommandPayload`, `SplitGraphicsObjectCommandPayload`, `DuplicateGraphicsObjectCommandPayload`, `RemoveGraphicsObjectsCommandPayload`, `build_graphics_track_request`, `build_graphics_object_request`, `graphics_default_title`, `graphics_default_lower_third`, `graphics_default_graphic` | [Titles / Graphics Contract](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)，`tests/app/test_graphics_drop_commands.py`、`tests/editing/test_graphics_edits.py` |
| `movix.app.graphics_presets` | `GraphicsStylePreset`, `GRAPHICS_STYLE_PRESETS`, `graphics_style_preset`, `apply_graphics_style_preset` | [Titles / Graphics Contract §11](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)，`tests/app/test_graphics_presets.py`、`tests/ui/test_qt_graphics_presets_animation_semantic.py` |
| `movix.app.animation_commands` | `ImportAnimationResourceCommandPayload`, `RemoveAnimationResourceCommandPayload`, `animation_resource_id`, `create_animation_resource`, `animation_default_sticker`, `build_animation_request` | [Titles / Graphics Contract §12](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md#12-动态贴纸与-lottietgc-uc-003)、[Project JSON v0.16](../formats/PROJECT_JSON_V0_16.md)，`tests/editing/test_animation_sticker_edits.py`、`tests/ui/test_qt_animation_sticker_semantic.py` |
| `movix.app.media_audition` | `MediaAuditionOwner`, `MediaAuditionState`, `MediaAuditionStatus`, `MediaAuditionTarget` | [Media Favorites §6](../media/MEDIA_FAVORITES_V0_1.md)，`tests/app/test_media_audition.py`、`tests/ui/test_qt_media_audition_semantic.py` |

### 2.16A 受控创意 LUT 投影（2 个模块 + 3 个名称）

`COLR-UC-001` 的 Inspector 投影与库列表：只读 Project 事实与一次新鲜库解析，不写工程、不产生像素。

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.clip_lut` | `ClipLutTarget`, `build_clip_lut_target`, `build_lut_library_items` | [Color Contract §12](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)，`tests/app/test_clip_lut_admission.py`、`tests/ui/test_qt_clip_lut_semantic.py` |

### 2.16 Canvas 多选与批量 Transform（9）

`FXK-UC-003` 的画布选择视图与批量手势映射。两者都是纯计算与投影，不拥有选择真相、不写 Project。

| Owner module | 当前公共名称 | 详细 Contract / 测试 |
| --- | --- | --- |
| `movix.app.canvas_selection` | `build_canvas_selection_projection` | [Effects Contract §9.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#95-画布多选与批量变换2026-10-28-交付)，`tests/app/test_batch_transform.py` |
| `movix.app.batch_transform` | `BatchFitGesture`, `BatchRotateGesture`, `BatchScaleGesture`, `BatchTransformGesture`, `BatchTransformKeyframePlan`, `BatchTransformMemberPlan`, `BatchTransformPlan`, `BatchTranslateGesture`, `ClipFitMode`, `plan_batch_transform` | [Effects Contract §9.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#95-画布多选与批量变换2026-10-28-交付)、[§9.8](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#98-显式完整显示--铺满画布2026-11-04-交付)，`tests/app/test_batch_transform.py`、`tests/app/test_frame_size_fit.py`、`tests/app/test_monitor_draft.py`、`tests/ui/test_qt_canvas_multi_selection_semantic.py`、`tests/ui/test_qt_frame_size_fit_semantic.py` |

## 3. 公开边界说明

- `ProjectSession`是每标签Project、history、saved baseline、dirty、Project revision与commit的唯一owner。
- `Workspace`是Project tab、canonical path registry/reservation、lifecycle operation、aggregate Exit、global Export lease与唯一`MediaObservationOwner` composition的唯一owner；它在标签提交点向注入的恢复 owner 登记该标签的 session。
- `ProjectRecoveryOwner` 是恢复保护的唯一 owner；Qt 只投影它的 `observe()`，恢复对话框与 Welcome 分区不缓存、不推断恢复状态。
- `WorkspaceCommandRouter`是当前产品唯一command Router，只拥有command invocation、projection与outer continuation correlation；不复制Project、history、Exit或Export job truth。
- command-state恰好10项公共名称；registry与application projection owner保持`movix.app.workspace_commands`私有，`CommandStateCoordinator`不公开。
- aggregate Exit 公共 DTO family 供 Qt 从 `movix.app` 根入口消费；Qt 不应从 owner module 私有路径导入。
- `Workspace.media_observation_owner`只返回该Workspace唯一的`movix.media.MediaObservationOwner`；Qt通过它的opaque scope订阅FULL_SCAN evidence，不直接probe。
- `MediaObservationBatchPlan`与`build_media_observation_batch_plan()`由`movix.app.media_observation_planning`拥有；它们只按当前Program unique dependency Asset集合生成精确排序的immutable batch plan，不执行媒体I/O、不修改Project，Qt只从`movix.app`根入口消费这两个名称。
- Preview公开协调器只消费exact `ProgramEvaluationSuccess`；`evaluate_preview_program_preflight()`拥有Program求值、realtime evidence与shared preflight admission。
- `_WorkspaceExitDialog` 是 Qt 私有产品 adapter，不进入 `movix.ui.qt.__all__` 或本地图。
- 当前per-tab Preview/Export runtime与global Export lease已经接入产品；正式 Media Import Review、严格 Media Relink review、Strict Media Replace review、Strict Stream Reselect review 与 Media Asset removal 已分别通过 `MediaImportConfirmation`、`MediaRelinkConfirmation`、`MediaReplaceConfirmation`、`MediaStreamReselectConfirmation`、`MediaRemoveAssetConfirmation` 进入同一 Router/ProjectSession 事务。Media 素材箱创建/重命名/删除、批量归属与低风险 metadata override 通过 `MediaCreateBinCommandPayload`/`MediaRenameBinCommandPayload`/`MediaDeleteBinCommandPayload`/`MediaMoveAssetsCommandPayload`/`MediaSetAssetMetadataCommandPayload` 进入同一事务边界；删除影响由 `movix.app.media_bins` 的纯投影提供。Media Panel runtime、registry、command projection owner和Export具体状态仍不进入`movix.app.__all__`。

## 4. 演进检查

公共名称新增、删除、重命名或改变时，应同步核对 owner module、package root 显式导入、`__all__`、详细 Contract、契约测试与两级 API Map。阶段状态仅在真实阶段能力变化时更新 `docs/PROJECT_CONTEXT.md`。
