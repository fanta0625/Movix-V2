# Movix v2 Python Package API Maps

## 1. 文档定位

- 状态：当前公共 Python 导入面导航。
- 名称oracle：各包`__all__`是当前公共名称的唯一代码真相；`__init__.py`显式导入和实际`getattr`只用于验证这些名称可从包根导入。
- 范围：只登记已经实现、已经公开、能够从约定包入口导入的名称。
- 非目标：不定义字段、枚举值、Protocol细节、状态机、错误模型、revision规则或数据格式。

计划名称、owner module中的私有foundation和测试seam不得进入本文。具体行为与数据结构由链接的详细Contract和契约测试拥有；本文不能作为运行时manifest或测试oracle。

表中的owner module只表示实现归属和维护导航，不承诺调用方直接从该模块导入；稳定公共入口是表中对应package根。

当前覆盖的公共入口：

| Package | 当前唯一名称数 | 详细导航 |
| --- | ---: | --- |
| `movix.core` | 40 | §2 |
| `movix.compiler` | 2 | §3 |
| `movix.editing` | 21 | §4 |
| `movix.media` | 24 | §5 |
| `movix.export` | 91 | §6 |
| `movix.app` | 105 | §7与[App Python API Map](app/APP_PYTHON_API_V0_1.md) |
| `movix.ui` | 11 | §8.1 |
| `movix.ui.viewmodel` | 6 | §8.2 |
| `movix.ui.qt` | 20 | §8.3 |

`movix`根包当前没有`__all__`，不另行登记一组跨包聚合API。

## 2. `movix.core`（40）

公共入口：`from movix.core import ...`。

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| Project JSON schema / `movix.core._project_json` | `PROJECT_JSON_LEGACY_SCHEMAS`, `PROJECT_JSON_SCHEMA`, `PROJECT_JSON_SUPPORTED_SCHEMAS` | [Project JSON v0.2](formats/PROJECT_JSON_V0_2.md)，`tests/core/test_project_json*.py` |
| 基础类型 / `movix.core._types` | `EntityId`, `JSONValue`, `Metadata`, `SecondsValue` | [Core Python API v0.1](core/TIMELINE_CORE_PYTHON_API_V0_1.md) |
| 时间 / `movix.core.time` | `FrameRate`, `Time`, `TimeRange` | [Core v0.1](core/TIMELINE_CORE_V0_1.md)，`tests/core/test_time.py` |
| 枚举与错误 / `movix.core.enums`, `movix.core.errors` | `ConformPolicy`, `StreamKind`, `TrackKind`, `VideoFrameRateMode`, `CoreError`, `ErrorCode` | [Core v0.1](core/TIMELINE_CORE_V0_1.md)，[Core v0.2](core/TIMELINE_CORE_V0_2.md) |
| 工程模型 / `movix.core.models` | `AVClipLink`, `Asset`, `AssetStream`, `AudioStream`, `ContainerStreamBinding`, `MediaClip`, `Project`, `TextClip`, `Timeline`, `TimelineItem`, `Track`, `VideoDisplayTransform`, `VideoStream` | [Core Python API v0.1](core/TIMELINE_CORE_PYTHON_API_V0_1.md)，[Core Python API v0.2](core/TIMELINE_CORE_PYTHON_API_V0_2.md)，`tests/core/` |
| 编辑器 / `movix.core.editor` | `LinkedAVClips`, `LinkedAVSplitIds`, `LinkedAVSplitResult`, `SplitResult`, `TimelineEditor` | [Core Python API v0.2](core/TIMELINE_CORE_PYTHON_API_V0_2.md)，`tests/core/test_editor.py`, `tests/core/test_linked_av_editing.py` |
| 视频节目解析 / `movix.core.media_time` | `ResolvedVideoContent`, `ResolvedVideoGap`, `ResolvedVideoLayer`, `ResolvedVideoOutsideTimeline`, `VideoTimeResolution`, `resolve_video_at` | [Core v0.2](core/TIMELINE_CORE_V0_2.md)，`tests/core/test_media_time.py` |

M1–M3目标模型的私有foundation当前不在`movix.core.__all__`，不得提前登记其计划名称。

## 3. `movix.compiler`（2）

| Owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| `movix.compiler.simple_plan` | `SIMPLE_PLAN_SCHEMA`, `compile_simple_plan` | [Simple Plan JSON v0.1](formats/SIMPLE_PLAN_JSON_V0_1.md)，`tests/compiler/test_simple_plan.py` |

## 4. `movix.editing`（21）

公共入口：`from movix.editing import ...`。这些名称描述当前legacy Timeline editing运行事实，不代表目标原生Project editing公共面。

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| graph snapshots / `movix.editing._snapshots` | `AVClipLinkSnapshot`, `ClipSnapshot`, `LinkedAVSnapshot`, `PlacedClipSnapshot` | [v0.6 Plan](architecture/MOVIX_V2_V0_6_PLAN.md)，[v0.7 Plan](architecture/MOVIX_V2_V0_7_PLAN.md)，`tests/editing/` |
| commands / `movix.editing.commands` | `ClipEditState`, `DeleteClipCommand`, `DeleteLinkedAVCommand`, `EditCommand`, `HistoryEntry`, `MoveClipCommand`, `MoveLinkedAVCommand`, `SplitClipCommand`, `SplitLinkedAVCommand`, `TrimClipEndCommand`, `TrimClipStartCommand`, `TrimLinkedAVEndCommand`, `TrimLinkedAVStartCommand` | [v0.6 Plan](architecture/MOVIX_V2_V0_6_PLAN.md)，[v0.9 Plan](architecture/MOVIX_V2_V0_9_PLAN.md)，`tests/editing/test_timeline_edit_session.py`, `tests/editing/test_linked_av_timeline_edit_session.py` |
| history / `movix.editing.history` | `EditHistory` | [v0.6 Plan](architecture/MOVIX_V2_V0_6_PLAN.md)，`tests/editing/` |
| session / `movix.editing.session` | `EditingError`, `EditSessionResult`, `TimelineEditSession` | [v0.6 Plan](architecture/MOVIX_V2_V0_6_PLAN.md)，`tests/editing/` |

[Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)中的NPE候选属于已接受的未来cutover设计，不是当前API。只有NPE-CUT实际完成后，才能在同一批次用真实`__all__`替换本节当前21项。

## 5. `movix.media`（24）

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| audio time / `movix.media.audio_time` | `AudioOutputSpec`, `AudioSampleFormat`, `AudioSampleWindow`, `audio_sample_index_at_or_after`, `map_audio_physical_time_to_timeline`, `resolve_audio_sample_window` | [Audio Playback Resolution](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)，`tests/media/test_audio_time.py` |
| binding / `movix.media.binding` | `select_bound_stream` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md)，`tests/media/test_binding.py` |
| error / `movix.media.errors` | `MediaError`, `MediaErrorDetails` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md) |
| import / `movix.media.importing` | `import_probed_asset` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md)，`tests/media/test_importing.py` |
| playback audio / `movix.media.playback_audio` | `AudioDecodeCancelled`, `DecodedAudioSegment`, `DecodedPCMBlock`, `PyAVAudioDecodeRequest`, `decode_audio_with_pyav`, `select_bound_pyav_stream` | [Audio Playback Resolution](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)，`tests/media/test_playback_audio.py` |
| probe / `movix.media.probe` | `CadenceProbeMode`, `IgnoredStream`, `MediaDiagnostic`, `MediaProbe`, `ProbedAudioStream`, `ProbedStream`, `ProbedVideoStream`, `probe_local_media` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md)，`tests/media/test_probe_models.py` |

## 6. `movix.export`（91）

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| backend / `movix.export.backend` | `ExportBackendRequest`, `ExportReceipt`, `OutputValidationReport`, `PyAVSourceRevisionObserver`, `export_with_pyav`, `inspect_pyav_capability` | [Export Backend](export/EXPORT_BACKEND_V0_1.md)，`tests/export/test_pyav_export_backend.py` |
| errors / `movix.export.errors` | `ExportBackendError`, `ExportBackendErrorCode`, `ExportBackendErrorDetails`, `ExportPhase`, `ExportPlanError`, `ExportPlanErrorCode`, `ExportPlanErrorDetails` | [Export Plan](export/EXPORT_PLAN_V0_1.md)，[Export Backend](export/EXPORT_BACKEND_V0_1.md) |
| coordinator / `movix.export.coordinator` | `ExportBackendPort`, `ExportCallbacks`, `ExportCoordinator`, `ExportCoordinatorError`, `ExportCoordinatorErrorCode`, `ExportError`, `ExportProgress`, `ExportState`, `ExportStatus`, `PyAVExportBackend` | [Export Coordination](export/EXPORT_COORDINATION_V0_1.md)，`tests/export/test_export_coordinator.py` |
| fake / `movix.export.fakes` | `FakeExportBackend` | [Export Coordination](export/EXPORT_COORDINATION_V0_1.md) |
| plan/model / `movix.export.models` | `AudioOutputWindow`, `AudioRenderSource`, `EXPORT_AUDIO_SAMPLE_RATE`, `EXPORT_PLAN_VERSION`, `ExportAudioSilenceReason`, `ExportAudioSpec`, `ExportChromaSubsampling`, `ExportColorMatrix`, `ExportColorPrimaries`, `ExportColorRange`, `ExportColorTransfer`, `ExportDynamicRange`, `ExportFitMode`, `ExportPlan`, `ExportPreset`, `ExportPresetId`, `ExportVideoFrameKind`, `ExportVideoFrameTarget`, `ExportVideoSpec`, `ObservedSourceStream`, `OutputColorContract`, `RenderSegment`, `RenderSource`, `SourceMediaRevision`, `SourceRevisionContext`, `SourceRevisionRequest`, `SourceRevisionSignature`, `SourceStreamRequirement`, `VideoRenderSource` | [Export Plan](export/EXPORT_PLAN_V0_1.md)，`tests/export/test_export_plan.py` |
| planning / `movix.export.planning` | `build_export_plan`, `get_export_preset`, `resolve_export_video_frame`, `video_frame_index_at_or_after` | [Export Plan](export/EXPORT_PLAN_V0_1.md) |
| profiles / `movix.export.profiles` | `EncoderProfileFamily`, `EncoderProfileFamilyId`, `H264LevelPolicy`, `H264_MF_SOFTWARE_CANDIDATE_V1`, `LIBX264_REFERENCE_V1`, `MetadataPolicy`, `NegativeTimestampPolicy`, `ProviderId`, `ProviderVariant`, `RateControlMode`, `STANDARD_H264_SDR_V1`, `STANDARD_H264_SDR_V2`, `SceneCutPolicy`, `SourceColorPolicy`, `StreamTimeBasePolicy`, `TimestampOriginPolicy` | [Export Backend](export/EXPORT_BACKEND_V0_1.md)，[ADR-0002](adr/0002-desktop-export-codec-provider-and-distribution.md) |
| capability resolution / `movix.export.resolving` | `CapabilityIssue`, `CapabilityReport`, `ColorConversionPolicy`, `ExecutionPolicy`, `ResolvedEncodingSpec`, `resolve_encoding_spec` | [Export Backend](export/EXPORT_BACKEND_V0_1.md) |
| source revision / `movix.export.revision` | `SourceRevisionComparison`, `SourceRevisionObserver`, `compare_source_revisions`, `source_revision_signature` | [Export Plan](export/EXPORT_PLAN_V0_1.md)，`tests/export/test_source_revision.py` |
| validation / `movix.export.validation` | `AudioBlockDescriptor`, `SourceColorAssumption`, `SourceColorDecision`, `SourceColorFieldState`, `SourceColorObservation`, `VideoFrameDescriptor`, `validate_audio_block_partition`, `validate_source_color` | [Export Backend](export/EXPORT_BACKEND_V0_1.md)，`tests/export/test_encoding_contract.py` |

## 7. `movix.app`（105）

[App Python API Map](app/APP_PYTHON_API_V0_1.md)按8个能力族列出全部105个当前名称、owner module、详细Contract和测试入口。代码真相仍是`src/movix/app/__init__.py`。

当前105项属于legacy单活动`DocumentSession`/Timeline editing运行事实及已公开的preview、storage、command-state、Router等能力。NPE与Workspace目标API尚未实现或公开，不得进入当前地图。

## 8. UI公共入口

### 8.1 `movix.ui`（11）

| Owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| `movix.ui.intents` | `DeleteClipIntent`, `MoveClipIntent`, `SplitClipIntent`, `TrimClipEndIntent`, `TrimClipStartIntent` | [v0.7 Plan](architecture/MOVIX_V2_V0_7_PLAN.md)，`tests/ui/` |
| `movix.ui.preview` | `PreviewError`, `PreviewErrorKind`, `PreviewFrame`, `PreviewRequest`, `PreviewState`, `PreviewStatus` | [v0.8 Plan](architecture/MOVIX_V2_V0_8_PLAN.md)，`tests/ui/test_qt_preview.py` |

### 8.2 `movix.ui.viewmodel`（6）

| Owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| `movix.ui.viewmodel.timeline` | `ClipKind`, `ClipView`, `TimeTick`, `TimelineViewModel`, `TrackView` | [Core Python API v0.2](core/TIMELINE_CORE_PYTHON_API_V0_2.md)，`tests/ui/test_timeline_view_model.py` |
| `movix.ui.viewmodel.time_mapping` | `pixel_x_to_time` | `tests/ui/test_time_mapping.py` |

### 8.3 `movix.ui.qt`（20）

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| re-exported intents / `movix.ui.intents` | `MoveClipIntent`, `TrimClipEndIntent`, `TrimClipStartIntent` | [v0.7 Plan](architecture/MOVIX_V2_V0_7_PLAN.md) |
| audio / `movix.ui.qt.audio_playback` | `PyAVAudioDecoderAdapter`, `QtAudioDeviceAdapter`, `QtAudioFormatAttempt`, `QtAudioFormatSelection`, `select_qt_audio_output_format` | [v0.10 Plan](architecture/MOVIX_V2_V0_10_PLAN.md)，`tests/ui/test_qt_audio_playback.py` |
| preview controller / `movix.ui.qt.av_preview_controller` | `QtAVPreviewController` | [v0.10 Plan](architecture/MOVIX_V2_V0_10_PLAN.md)，`tests/ui/test_qt_av_preview_controller.py` |
| preview panel / `movix.ui.qt.preview_panel` | `ReferencePreviewPanel` | [v0.10 Plan](architecture/MOVIX_V2_V0_10_PLAN.md)，`tests/ui/test_qt_av_preview_controller.py` |
| real media / `movix.ui.qt.real_media` | `PyAVVideoDecoderAdapter`, `QtAVPreviewFrame`, `QtPreviewFrame`, `RealMediaAdapter`, `decode_preview_frame` | [v0.10 Plan](architecture/MOVIX_V2_V0_10_PLAN.md)，`tests/ui/test_qt_real_media.py` |
| fake media / `movix.ui.qt.fake_media` | `FakeMediaAdapter` | [v0.8 Plan](architecture/MOVIX_V2_V0_8_PLAN.md)，`tests/ui/test_qt_preview.py` |
| export controller / `movix.ui.qt.export_controller` | `QtExportController` | [v0.11 Plan](architecture/MOVIX_V2_V0_11_PLAN.md)，`tests/ui/test_qt_export.py` |
| export panel / `movix.ui.qt.export_panel` | `ExportPanel` | [v0.11 Plan](architecture/MOVIX_V2_V0_11_PLAN.md)，`tests/ui/test_qt_export.py` |
| Timeline scene / `movix.ui.qt.timeline_scene` | `TimelineScene` | [v0.7 Plan](architecture/MOVIX_V2_V0_7_PLAN.md)，`tests/ui/test_qt_timeline_viewer.py` |
| Timeline view / `movix.ui.qt.timeline_view` | `TimelineView` | [v0.7 Plan](architecture/MOVIX_V2_V0_7_PLAN.md)，`tests/ui/test_qt_timeline_viewer.py` |

private Product Shell、command adapters、Canvas session和NPE test harness即使可从owner module定向导入，也不属于上述公共入口。

## 9. 维护规则

新增、删除、重命名或改变任一公共API时，必须同步检查：

1. owner module及依赖方向；
2. package `__init__.py`的显式导入与`__all__`；
3. 对应详细Contract与契约测试；
4. 本文相应包清单；
5. 若为`movix.app`，同时更新[App Python API Map](app/APP_PYTHON_API_V0_1.md)。

公共导入测试直接验证代码，不解析本文。阶段状态只有实际变化时才更新`PROJECT_CONTEXT.md`。
