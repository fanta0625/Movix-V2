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
| `movix.core` | 206 | §2 |
| `movix.compiler` | 2 | §3 |
| `movix.editing` | 108 | §4 |
| `movix.program` | 47 | §5 |
| `movix.preflight` | 51 | §6 |
| `movix.media` | 151 | §7 |
| `movix.export` | 113 | §8 |
| `movix.app` | 368 | §9与[App Python API Map](app/APP_PYTHON_API_V0_1.md) |
| `movix.ui` | 24 | §10.1 |
| `movix.ui.viewmodel` | 8 | §10.2 |
| `movix.ui.qt` | 19 | §10.3 |

`movix`根包当前没有`__all__`，不另行登记一组跨包聚合API。

## 2. `movix.core`（222）

公共入口：`from movix.core import ...`。

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| Project JSON error/版本 / `movix.core._project_document_fields`, `movix.core._project_codec` | `ProjectFormatError`, `ProjectFormatErrorCode`, `PROJECT_JSON_SCHEMA` | [Project JSON v0.11](formats/PROJECT_JSON_V0_11.md)，`tests/core/test_composite_project_chain.py` |
| Project aggregate与Sequence / `movix.core._project` | `Project`, `Sequence` | [Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.16](formats/PROJECT_JSON_V0_16.md)，`tests/core/test_composite_project_aggregate.py` |
| 动态贴纸资源与对象 / `movix.core._animation_sticker` | `AnimationResource`, `AnimationPlayback`, `AnimationStickerObject`, `animation_source_frame`, `is_content_sha256`, `ANIMATION_FORMAT_LOTTIE_JSON`, `ANIMATION_FORMATS`, `ANIMATION_NAME_MAX_LENGTH`, `ANIMATION_PLAYBACK_SPEED_MIN`, `ANIMATION_PLAYBACK_SPEED_MAX`, `ANIMATION_RESOURCE_MAX_BYTES`, `ANIMATION_RESOURCE_MAX_DIMENSION`, `ANIMATION_RESOURCE_MAX_FRAME_COUNT`, `ANIMATION_RESOURCE_MAX_FRAME_RATE`, `ANIMATION_STICKER_MIN_WIDTH_FRACTION`, `ANIMATION_STICKER_MAX_WIDTH_FRACTION` | [Titles / Graphics Contract §12](titles/TITLES_GRAPHICS_CONTRACT_V0_1.md#12-动态贴纸与-lottietgc-uc-003)、[Project JSON v0.16](formats/PROJECT_JSON_V0_16.md)，`tests/core/test_animation_sticker.py`、`tests/program/test_program_animation_sticker.py` |
| semantic snapshot / `movix.core._project_snapshot` | `ProjectSemanticSnapshot`, `create_project_semantic_snapshot`, `create_cover_content_digest` | [Project JSON v0.15](formats/PROJECT_JSON_V0_15.md)，`tests/core/test_project_semantic_snapshot_foundation.py`、`tests/core/test_sequence_cover_frame.py` |
| Sequence节目设置 / `movix.core._sequence_program` | `ProgramCanvas`, `ProgramSettings` | [Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)，`tests/core/test_composite_project_aggregate.py` |
| Sequence point marker / `movix.core._sequence_marker` | `MarkerColor`, `SequenceMarker` | [Sequence / Program Model §4.3.1](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)，`tests/core/test_sequence_marker.py` |
| Sequence cover-frame selection / `movix.core._cover_frame` | `SequenceCoverFrame`, `SEQUENCE_COVER_FRAME_MAX_IMAGE_EDGE` | [Export Coordination §9.1](export/EXPORT_COORDINATION_V0_1.md)、[Project JSON v0.15](formats/PROJECT_JSON_V0_15.md)，`tests/core/test_sequence_cover_frame.py` |
| Timeline graph / `movix.core._timeline` | `Timeline`, `Track` | [Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)，`tests/core/test_composite_timeline.py` |
| Timeline transition / `movix.core._transition` | `Transition`, `TransitionAlignment`, `TransitionColor`, `TransitionIssue`, `TransitionKind`, `timeline_transition_issues`, `transition_program_range`, `transition_required_handles`, `validate_timeline_transitions` | [Effects Contract §3.5](effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#35-timeline-owned-transition)、[Project JSON v0.11](formats/PROJECT_JSON_V0_11.md)，`tests/core/test_timeline_transitions.py` |
| Timeline editor / `movix.core._timeline_editor` | `DetachPlacement`, `DetachTrackResult`, `TimelineEditor`, `crossing_insert_track_ids`, `participating_track_ids` | [Sequence / Program Model §15](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)，`tests/core/test_composite_track_editor.py`、`tests/core/test_composite_detach.py` |
| Clip 时间映射 / `movix.core._time_map` | `ClipConstantSpeed`, `ClipFreeze`, `ClipTimeMap`, `MIN_CLIP_SPEED`, `MAX_CLIP_SPEED`, `clip_played_source_duration`, `clip_retained_tail`, `clip_source_offset`, `clip_program_duration`, `floor_to_edit_frames`, `element_played_source_range` | [Clip 时间映射 Contract](core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md)、[Project JSON v0.13](formats/PROJECT_JSON_V0_13.md)，`tests/core/test_clip_time_map.py` |
| 复合Clip聚合 / `movix.core._clip` | `Clip`, `ClipElement`, `MediaElement`, `VideoElement`, `AudioElement`, `SubtitleElement`, `absolute_element_range`, `validate_clip_media_bindings` | [ADR-0008](adr/0008-composite-clip-element-aggregate.md)、[Sequence / Program Model §15](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)，`tests/core/test_composite_clip.py`、`tests/core/test_composite_clip_codec.py` |
| Element / Track / Clip audio controls / `movix.core._audio_mix` | `AudioElementMix`, `ClipAudioFade`, `AudioFadeEnvelope`, `audio_fade_gain`, `AUDIO_LEVEL_MIN_DB`, `AUDIO_LEVEL_MAX_DB` | [Audio Mix Controls](media/AUDIO_MIX_CONTROLS_V0_1.md)，`tests/editing/test_audio_mix_controls.py`、`tests/core/test_clip_audio_fade.py` |
| Clip 合成参数 / `movix.core._clip` | `ClipBlendMode`, `ClipCompositing`, `ClipTransform`, `CLIP_TRANSFORM_POSITION_LIMIT`, `CLIP_TRANSFORM_SCALE_MAX`, `CLIP_TRANSFORM_SCALE_MIN` | [Effects / Compositing Contract §3](effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、[Project JSON v0.11](formats/PROJECT_JSON_V0_11.md)，`tests/core/test_composite_clip_compositing.py`、`tests/core/test_clip_blend_mode.py` |
| 颜色值 / `movix.core._color` | `ClipColorAdjustments`, `VideoColorInterpretation`, `ProgramColorIntent`, `ColorPrimaries`, `ColorTransfer`, `ColorMatrix`, `ColorRange`, `ColorMetadataField`, `ColorInterpretationOrigin`, `CLIP_COLOR_*` | [Color Contract §3](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)、[Project JSON v0.11](formats/PROJECT_JSON_V0_11.md)，`tests/core/test_clip_color.py` |
| 创意 LUT 值 / `movix.core._lut` | `ClipCreativeLut`, `is_creative_lut_id`, `CLIP_LUT_ID_PREFIX`, `CLIP_LUT_MIN_SIZE`, `CLIP_LUT_MAX_SIZE`, `CLIP_LUT_NAME_MAX_LENGTH` | [Color Contract §12](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)、[Project JSON v0.14](formats/PROJECT_JSON_V0_14.md)，`tests/core/test_clip_lut.py` |
| 颜色编辑事务 / `movix.editing` | `SetClipColorEdit`, `SetVideoColorInterpretationEdit`, `RemoveVideoColorInterpretationEdit` | [Color Contract §3/§10](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)、[Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)，`tests/core/test_clip_color.py`、`tests/ui/test_clip_color_semantic.py` |
| 输入颜色与 scopes / `movix.media.color`、`movix.media.scopes` | `VideoColorFacts`, `VideoColorState`, `ColorFieldState`, `ColorReadiness`, `ColorReadinessState`, `resolve_color_readiness`, `observe_video_color`, `derive_color_interpretation`, `encode_native_color_grade`, `ProgramScopeKind`, `ProgramScopeMeasurement`, `measure_program_scopes`, `PROGRAM_SCOPE_*` | [Color Contract §4/§7/§8](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)，`tests/media/test_input_color.py`、`tests/media/test_native_color_scopes.py` |
| Program 颜色消费 / `movix.program` | `ProgramVideoLayer.color`、`ProgramInstantVideo.color`、`ProgramExecutionWindowVideo.color`、`ProgramVideoLayer.lut`、`ProgramCapabilityKind.VIDEO_CLIP_COLOR_GRADE`、`ProgramCapabilityKind.VIDEO_CLIP_CREATIVE_LUT` | [Color Contract §5](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)，`tests/program/test_program_semantics_models.py`、`tests/ui/test_qt_preview_color.py` |
| 创意 LUT 资源 / `movix.media.lut` | `LutGrid`, `CubeLutDocument`, `LutLibrary`, `LutLibraryEntry`, `LutResolution`, `LutResolutionState`, `LutResourceError`, `ResolvedCreativeLut`, `parse_cube_lut`, `lut_content_id`, `resolve_creative_lut`, `encode_native_lut`, `builtin_lut_root`, `default_lut_library`, `CUBE_LUT_MAX_FILE_BYTES` | [Color Contract §12](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)，`tests/media/test_lut_library.py`、`tests/media/test_lut_compositor.py` |
| Clip effect stack / mask / chroma key / `movix.core._effects` | `ClipEffect`, `ClipEffectKind`, `CropEffectParams`, `BlurEffectParams`, `SharpenEffectParams`, `ChromaKeyEffectParams`, `EffectMask`, `EffectMaskShape`, `EffectParams`, `CLIP_EFFECT_BLUR_RADIUS_MAX`, `default_effect_params` | [Effects / Compositing Contract §3.6、§9.7](effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、[Project JSON v0.15](formats/PROJECT_JSON_V0_15.md)，`tests/core/test_clip_effects.py`、`tests/core/test_clip_chroma_key.py`、`tests/media/test_chroma_key_compositor.py` |
| Title / Lower Third / Graphic 对象、样式、背景与 Fade / `movix.core._graphics` | `GRAPHICS_SIZE_FRACTION_MIN`, `GRAPHICS_SIZE_FRACTION_MAX`, `GRAPHICS_OUTLINE_WIDTH_FRACTION_MAX`, `GRAPHICS_SHADOW_OFFSET_FRACTION_MAX`, `GRAPHICS_MAX_WIDTH_FRACTION_MIN`, `GRAPHICS_MAX_WIDTH_FRACTION_MAX`, `GRAPHICS_LINE_SPACING_MIN`, `GRAPHICS_LINE_SPACING_MAX`, `GRAPHICS_LETTER_SPACING_MIN`, `GRAPHICS_LETTER_SPACING_MAX`, `GRAPHICS_SHAPE_SIZE_FRACTION_MIN`, `GRAPHICS_TEXT_MAX_CHARACTERS`, `GRAPHICS_WEIGHTS`, `GRAPHICS_FADE_PARTS`, `GRAPHICS_TEXT_ANIMATION_PRESETS`, `GRAPHICS_TEXT_ANIMATION_EASINGS`, `TitleObject`, `LowerThirdObject`, `GraphicObject`, `GraphicsItem`, `GraphicsKind`, `GraphicsTrack`, `GraphicsTextBlock`, `GraphicsTextStyle`, `GraphicsFont`, `GraphicsColor`, `GraphicsAlignment`, `GraphicsOutline`, `GraphicsShadow`, `GraphicsShape`, `GraphicsShapeStyle`, `GraphicsFade`, `GraphicsTextAnimation`, `GraphicsTextAnimationPreset`, `GraphicsTextAnimationEasing`, `graphics_fade_alpha`, `validate_graphics_objects_against_program`, `PROJECT_JSON_V11_SCHEMA` | [Titles / Graphics Contract](titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)、[Project JSON v0.13](formats/PROJECT_JSON_V0_13.md)，`tests/core/test_graphics_model.py` |
| Caption Track / cue / 样式 / `movix.core._caption` | `CaptionTrack`, `CaptionCue`, `CaptionStyle`, `CaptionFont`, `CaptionLanguage`, `CaptionColor`, `CaptionAlignment`, `CaptionOutline`, `CaptionShadow`, `CaptionBackground`, `CaptionPosition`, `CAPTION_SIZE_FRACTION_MIN`, `CAPTION_SIZE_FRACTION_MAX`, `CAPTION_OUTLINE_WIDTH_FRACTION_MAX`, `CAPTION_SHADOW_OFFSET_FRACTION_MAX`, `CAPTION_BACKGROUND_PADDING_FRACTION_MAX`, `CAPTION_MAX_WIDTH_FRACTION_MIN`, `CAPTION_MAX_WIDTH_FRACTION_MAX`, `CAPTION_TEXT_MAX_CHARACTERS`, `CAPTION_WEIGHTS`, `caption_frame_for_milliseconds`, `caption_time_for_frame`, `caption_milliseconds_for_time`, `validate_caption_cues_against_program` | [Caption Contract](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)、[Project JSON v0.11](formats/PROJECT_JSON_V0_11.md)、[ADR-0012](adr/0012-caption-text-layout-and-shared-rasterizer.md)，`tests/core/test_caption_model.py` |
| Clip keyframe animation / `movix.core._animation` | `AnimatableParameter`, `ClipAnimation`, `Keyframe`, `KeyframeInterpolation`, `ParameterTrack`, `PositionKeyframe`, `PositionValue`, `ScalarKeyframe`, `evaluate_track_value`, `interpolation_progress` | [Effects / Compositing Contract §3.7](effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、[Project JSON v0.11](formats/PROJECT_JSON_V0_11.md)，`tests/core/test_clip_animation.py`、`tests/core/test_clip_animation_structure.py` |
| 复合placement装配 / `movix.core._placement` | `PlacementComponent`, `assemble_clip` | [Workspace Lifecycle §29.8](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/core/test_composite_placement.py` |
| Clip 内容复制 / `movix.core._clip_edit` | `copy_clip` | [Unified History §19](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Workspace Lifecycle §30](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)，`tests/core/test_clip_copy.py` |
| Detach / `movix.core._detach` | `DetachResult`, `OriginalIdOwner`, `detach_clip_elements` | [Timeline Requirements §26](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087)，`tests/core/test_composite_detach.py` |
| Element取样 / `movix.core._sampling` | `ResolvedElementSample`, `resolve_element_audio_sample`, `resolve_element_video_sample` | [Timeline Filmstrip Sampling](media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)、[Timeline Waveform Sampling](media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)，`tests/core/test_composite_sampling.py` |
| semantic media target / `movix.core._media_target` | `MediaPathFlavor`, `LocalSemanticMediaTarget`, `SemanticMediaTarget` | [Expected Media Baseline](media/EXPECTED_MEDIA_BASELINE_V0_1.md)，`tests/core/test_media_target_foundation.py`、`tests/core/test_asset_semantic_media_target_foundation.py` |
| media locator codec / `movix.core._media_locator_codec` | `ProjectDocumentContext`, `MediaLocatorCodecError`, `decode_local_media_locator` | [Expected Media Baseline](media/EXPECTED_MEDIA_BASELINE_V0_1.md)，`tests/core/test_media_locator_v04_codec.py` |
| expected media baseline / `movix.core._expected_media_baseline` | `ExpectedMediaBaseline`, `PhysicalStreamSignature` | [Expected Media Baseline](media/EXPECTED_MEDIA_BASELINE_V0_1.md)，`tests/core/test_expected_media_baseline_foundation.py`、`tests/core/test_expected_media_baseline_codec.py` |
| 基础类型 / `movix.core._types` | `EntityId`, `JSONValue`, `Metadata`, `SecondsValue` | [Core Python API v0.1](core/TIMELINE_CORE_PYTHON_API_V0_1.md) |
| 时间 / `movix.core.time` | `FrameRate`, `Time`, `TimeRange` | [Core v0.1](core/TIMELINE_CORE_V0_1.md)，`tests/core/test_time.py` |
| local file observation / `movix.core._local_file_observation` | `LocalFileObservation`, `LocalFileType` | [Export Backend](export/EXPORT_BACKEND_V0_1.md)，`tests/core/test_local_file_observation.py` |
| 枚举与错误 / `movix.core.enums`, `movix.core.errors` | `ConformPolicy`, `ElementKind`, `StreamKind`, `TrackKind`, `VideoFrameRateMode`, `CoreError`, `ErrorCode` | [Core v0.1](core/TIMELINE_CORE_V0_1.md)，[Core v0.2](core/TIMELINE_CORE_V0_2.md) |
| graph模型 / `movix.core.models` | `Asset`, `AssetStream`, `AudioStream`, `ContainerStreamBinding`, `VideoDisplayTransform`, `VideoStream` | [Core Python API v0.1](core/TIMELINE_CORE_PYTHON_API_V0_1.md)，`tests/core/` |

上述70项已经从`movix.core`根公开；媒体位置、strict local locator codec、expected baseline与唯一v0.6 codec名称均来自现有Core owner module。v0.1–v0.5 runtime reader、migration、schema集合、旧`AVClipLink`/`MediaClip`/`TextClip` graph、`movix.core.editor`与`movix.core.media_time`入口已经删除；owner module中的其他内部装配、校验与测试seam未进入`__all__`。

## 3. `movix.compiler`（2）

| Owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| `movix.compiler.simple_plan` | `SIMPLE_PLAN_SCHEMA`, `compile_simple_plan` | [Simple Plan JSON v0.1](formats/SIMPLE_PLAN_JSON_V0_1.md)，`tests/compiler/test_simple_plan.py` |

## 4. `movix.editing`（107）

公共入口：`from movix.editing import ...`。当前公共面是原生Project统一history与typed editing边界。

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| Project edit operations / `movix.editing.project_edits` | `AddClipKeyframeEdit`, `AddClipKeyframesEdit`, `AddSequenceMarkerEdit`, `AddTimelineTransitionEdit`, `AppendClipsEdit`, `AssetEditOperation`, `build_paste_candidate`, `DeleteClipEdit`, `DeleteSequenceMarkerEdit`, `DetachClipEdit`, `GraphEditOperation`, `ImportMediaAssetsEdit`, `InsertClipsEdit`, `MoveClipEdit`, `MoveClipKeyframeEdit`, `MoveClipsEdit`, `MoveSequenceMarkerEdit`, `OverwriteClipsEdit`, `PasteClipPlacement`, `PasteClipsEdit`, `PlaceClipsEdit`, `ProjectEditOperation`, `ProjectEditRequest`, `RecolorSequenceMarkerEdit`, `RelinkMediaAssetEdit`, `RemoveClipKeyframeEdit`, `RemoveMediaAssetEdit`, `RemoveTimelineTransitionEdit`, `RemoveTrackEdit`, `RenameSequenceMarkerEdit`, `RenameTrackEdit`, `ReorderTrackEdit`, `ReplaceMediaAssetEdit`, `ReplaceProgramSettingsEdit`, `ReselectMediaStreamsEdit`, `ResetClipCompositingEdit`, `RippleTrimClipEndEdit`, `RippleTrimClipStartEdit`, `RollTrimEdit`, `SetClipKeyframeInterpolationEdit`, `SetElementMuteEdit`, `SetAudioElementMixEdit`, `SetClipAudioFadeEdit`, `SetClipSpeedEdit`, `CreateFreezeFrameEdit`, `SetClipLutEdit`, `SetSequenceCoverFrameEdit`, `SetTrackAudioLevelEdit`, `SetClipBlendModeEdit`, `SetClipMirrorEdit`, `SetClipOpacityEdit`, `SetClipTransformEdit`, `AddClipEffectEdit`, `MoveClipEffectEdit`, `RemoveClipEffectEdit`, `RemoveClipEffectMaskEdit`, `SetClipEffectEnabledEdit`, `SetClipEffectMaskEdit`, `SetClipEffectParamsEdit`, `SetClipEffectRangeEdit`, `SetMainMediaTrackEdit`, `SetTrackLockEdit`, `SetTrackMuteEdit`, `SetTrackSoloEdit`, `SetTrackSyncLockEdit`, `SlideClipEdit`, `SlipClipEdit`, `SplitClipEdit`, `TrimClipEndEdit`, `TrimClipStartEdit`, `UpdateClipKeyframeEdit`, `UpdateTimelineTransitionEdit` | [Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)，`tests/editing/test_composite_edit_operations.py`、`tests/editing/test_clip_keyframe_edit.py`、`tests/editing/test_clip_blend_mode_edit.py`、`tests/editing/test_sequence_marker_edits.py`、`tests/editing/test_append_clips_edit.py`、`tests/editing/test_insert_clips_edit.py`、`tests/editing/test_overwrite_clips_edit.py`、`tests/editing/test_place_clips_edit.py`、`tests/editing/test_paste_clips_edit.py`、`tests/editing/test_remove_media_asset_edit.py`、`tests/app/test_timeline_cross_track_move.py`、`tests/app/test_track_add_remove.py`、`tests/app/test_audio_mute_solo.py`、`tests/app/test_media_import_product.py`、`tests/app/test_media_relink_product.py`、`tests/app/test_media_remove_asset_product.py`、`tests/app/test_media_replace_product.py`、`tests/app/test_media_reselect_product.py` |
| typed result / `movix.editing.project_result` | `ProjectEditingError`, `ProjectEditingErrorCode`, `ProjectEditResult`, `ProjectEditStatus` | [Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)，`tests/editing/test_composite_operations.py` |
| bound editing façade / `movix.editing.project_session` | `ProjectEditObservation`, `ProjectEditSession`, `ProjectEditVersion` | [Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)，`tests/editing/test_composite_history.py` |
| history observation / `movix.editing.project_history` | `ProjectHistoryItemMetadata`, `ProjectHistoryObservation`, `ProjectMutationOrigin` | [Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)，`tests/editing/test_composite_history.py` |

| Title/Graphics 编辑操作 / `movix.editing._edits` | `AddGraphicsTrackEdit`, `DuplicateGraphicsObjectEdit`, `InsertGraphicsObjectsEdit`, `MoveGraphicsObjectEdit`, `RemoveGraphicsObjectsEdit`, `SetGraphicsFadeEdit`, `SetGraphicsObjectEdit`, `SetGraphicsTextAnimationEdit`, `SplitGraphicsObjectEdit`, `TrimGraphicsObjectEndEdit`, `TrimGraphicsObjectStartEdit` | [Titles / Graphics Contract](titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)，`tests/editing/test_graphics_edits.py` |

旧`TimelineEditSession`、`EditHistory`及legacy command/snapshot名称已经不在当前`movix.editing.__all__`；本地图不保留兼容清单、fallback或计划API。

## 5. `movix.program`（47）

公共入口：`from movix.program import ...`。当前公共面是只读、确定性、平台无关的Program Semantic Evaluation；它只依赖`movix.core`与标准库，不执行consumer preflight或媒体/backend I/O。

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| evaluator / `movix.program.evaluation` | `evaluate_full_program`, `evaluate_program_at`, `evaluate_program_range` | [Program Semantic Evaluation](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)，`tests/program/test_program_public_evaluators.py`、`tests/program/test_program_evaluation_audio_selection.py` |
| execution window / `movix.program.execution_window` | `compile_program_execution_window`, `ProgramExecutionWindow`, `ProgramExecutionWindowVideo`, `ProgramExecutionWindowVideoSample`, `ProgramExecutionWindowAudio`, `ProgramExecutionWindowAudioSegment` | [Program Semantic Evaluation §28](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[AV Preview §27](app/AV_PREVIEW_COORDINATION_V0_1.md)、[Caption Contract §8](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)，`tests/program/test_program_execution_window.py`、`tests/program/test_program_captions.py` |
| Title/Graphics 节目层 / `movix.program.models`, `movix.program.evaluation` | `ProgramGraphicsLayer`（`ProgramInstantSemantics.graphics_layers`、`ProgramFullSemantics.graphics_layers`、`ProgramRangeSemantics.graphics_layers`、`alpha_at`、`reveal_elapsed_at`） | [Titles / Graphics Contract](titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)，`tests/program/test_program_graphics.py` |
| Caption 节目层 / `movix.program.models`, `movix.program.execution_window` | `ProgramCaptionLayer`（`ProgramExecutionWindow.captions` / `caption_at`） | [Caption Contract §8](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)，`tests/program/test_program_captions.py` |
| version、query与correlation / `movix.program.models` | `PROGRAM_SEMANTICS_VERSION`, `ProgramInputCorrelation`, `FullProgramQuery`, `ProgramTimeQuery`, `ProgramRangeRequest`, `ProgramEvaluationQuery` | [Program Semantic Evaluation §5–§6](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)，`tests/program/test_program_models_foundation.py` |
| closed semantic enum / `movix.program.models` | `ProgramEvaluationMode`, `ProgramEvaluationStatus`, `ProgramTimeState`, `ProgramContentKind`, `ProgramAlignment`, `ProgramBackground` | [Program Semantic Evaluation §10–§12](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)，`tests/program/test_program_models_foundation.py` |
| semantic DTO与alias / `movix.program.models` | `ProgramCanvasIntent`, `ProgramHeader`, `ProgramSourceKey`, `ProgramVideoLayer`, `ProgramAudioSpan`, `ProgramSegment`, `ProgramInstantVideo`, `ProgramInstantAudio`, `ProgramInstantSemantics`, `ProgramFullSemantics`, `ProgramRangeSemantics`, `ProgramSemantics` | [Program Semantic Evaluation §26](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)，`tests/program/test_program_semantics_models.py`、`tests/program/test_program_segment_aggregation.py`、`tests/program/test_program_blend_modes.py` |
| dependency与capability / `movix.program.models` | `ProgramResourceFact`, `ProgramMediaRevisionConstraint`, `ProgramSourceDependency`, `ProgramCapabilityKind`, `ProgramCapabilityRequirement` | [Program Semantic Evaluation §14–§15](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)，`tests/program/test_program_evaluation_dependencies.py` |
| typed result / `movix.program.models` | `ProgramInvalidCode`, `ProgramUnsupportedCode`, `ProgramUnknownCode`, `ProgramEvaluationIssue`, `ProgramEvaluationSuccess`, `ProgramEvaluationInvalid`, `ProgramEvaluationUnsupported`, `ProgramEvaluationUnknown`, `ProgramEvaluationResult` | [Program Semantic Evaluation §10](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)，`tests/program/test_program_evaluation_admission.py`、`tests/program/test_program_public_api.py` |

上述47项均已从`movix.program`根公开；构造、扫描、admission、选择、聚合及forward/corruption/consumer projection测试seam未进入`__all__`。旧`ProgramFitMode`/`ProgramVideoSpan`不在当前公共面；历史linked-only silence类型与link-derived audio字段也不在当前公共面。

## 6. `movix.preflight`（51）

公共入口：`from movix.preflight import ...`。当前公共面是backend-independent的共享Program consumer preflight foundation；它只依赖`movix.core`、`movix.program`、`movix.media`公共纯值与标准库，不拥有Preview/Export最终policy、产品lifecycle或Qt/PyAV/backend接线。

详细Contract：[Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)。公共面测试：`tests/preflight/test_public_and_evaluation.py`、`tests/preflight/test_evidence_matrix.py`。

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| correlation / `movix.preflight._correlation` | `ConsumerKind`, `ConsumerPreflightStatus`, `ConsumerPreflightCorrelation`, `ConsumerPreflightCorrelationField`, `CorrelationComponentOwnerKind`, `RevisionRelation` | [Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/preflight/test_public_and_evaluation.py` |
| evidence / `movix.preflight._evidence` | `CapabilityEvidenceScope`, `CapabilitySupport`, `CapabilityUnknownReason`, `ProgramCapabilityEvidence`, `ProgramCapabilityEvidenceSet`, `MediaDecodeStatus`, `ProgramStreamEvidence`, `ProgramAssetEvidence`, `ProgramAssetObservationProvenance`, `ProgramLutEvidence`, `ProgramMediaEvidenceSet` | [Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/preflight/test_evidence_matrix.py`、`tests/preflight/test_public_and_evaluation.py` |
| issues / `movix.preflight._issues` | `ProgramSourceFactField`, `ProgramPreflightInvalidCode`, `ProgramPreflightStaleCode`, `ProgramPreflightBlockedCode`, `ProgramPreflightCombinationIssue`, `ProgramPreflightOriginIssue`, `ProgramPreflightRevisionIssue`, `ProgramPreflightAssetSetIssue`, `ProgramPreflightStreamSetIssue`, `ProgramPreflightCapabilitySetIssue`, `ProgramPreflightInvalidIssue`, `ProgramPreflightAssetStateIssue`, `ProgramPreflightAssetChangedIssue`, `ProgramPreflightDecodeIssue`, `ProgramPreflightBindingMissingIssue`, `ProgramPreflightBindingMismatchIssue`, `ProgramPreflightSourceFactIssue`, `ProgramPreflightCapabilityUnsupportedIssue`, `ProgramPreflightCapabilityUnknownIssue`, `ProgramPreflightColorIssue`, `ProgramPreflightLutIssue`, `ProgramPreflightBlockedIssue`, `ProgramPreflightStaleIssue`, `ProgramMediaRecoveryAction` | [Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/preflight/test_public_and_evaluation.py`、`tests/preflight/test_evidence_matrix.py` |
| evaluation / `movix.preflight._evaluation` | `ProgramConsumerPreflightRequest`, `ProgramPreflightReady`, `ProgramPreflightBlocked`, `ProgramPreflightStale`, `ProgramPreflightInvalid`, `ProgramConsumerPreflightResult`, `evaluate_program_consumer_preflight`, `accept_program_preflight_result` | [Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/preflight/test_public_and_evaluation.py` |
| request assembly / `movix.preflight._assembly` | `build_program_consumer_preflight_request`, `build_program_lut_evidence` | [Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/app/test_preview_program_preflight_adapter.py`、`tests/export/test_program_preflight_adapter.py` |

上述51项已经从`movix.preflight`根公开；名称、数量和可导入性以`src/movix/preflight/__init__.py`的`__all__`为代码真相。Preview/Export adapter分别由app/export拥有，共享package不拥有产品lifecycle或backend。

## 7. `movix.media`（166）

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| audio time / `movix.media.audio_time` | `AudioOutputSpec`, `AudioSampleFormat`, `AudioSampleWindow`, `audio_sample_index_at_or_after`, `map_audio_physical_time_to_timeline`, `resolve_audio_sample_window` | [Audio Playback Resolution](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)，`tests/media/test_audio_time.py` |
| binding / `movix.media.binding` | `select_bound_stream` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md)，`tests/media/test_binding.py` |
| error / `movix.media.errors` | `MediaError`, `MediaErrorDetails` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md) |
| import / `movix.media.importing` | `import_probed_asset`, `local_media_target` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md)，`tests/media/test_importing.py` |
| playback audio / `movix.media.playback_audio` | `AudioDecodeCancelled`, `DecodedAudioSegment`, `DecodedPCMBlock`, `PyAVAudioDecodeRequest`, `SUPPORTED_AUDIO_CHANNEL_COUNTS`, `decode_audio_with_pyav`, `select_bound_pyav_stream` | [Audio Playback Resolution](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)，`tests/media/test_playback_audio.py` |
| preview video session / `movix.media.preview_video` | `DecodedVideoFrame`, `PreviewVideoCancelToken`, `PreviewVideoDecodeCancelled`, `PreviewVideoSession`, `PreviewVideoSource`, `open_preview_video_session` | [A/V Preview §25](app/AV_PREVIEW_COORDINATION_V0_1.md)，`tests/media/test_preview_video_session.py`, `tests/ui/test_qt_real_media.py` |
| program audio mix / `movix.media.audio_mix` | `AudioMixContribution`, `AudioMixRequest`, `MixedAudioChunk`, `bytes_per_output_frame`, `decode_and_mix_audio`, `mix_pcm_payloads` | [Audio Playback Resolution §14](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)，`tests/media/test_audio_mix.py` |
| probe / `movix.media.probe` | `CadenceProbeMode`, `IgnoredStream`, `MediaDiagnostic`, `MediaProbe`, `ProbedAudioStream`, `ProbedStream`, `ProbedVideoStream`, `probe_local_media` | [Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md)，`tests/media/test_probe_models.py` |
| expected-media observation/comparison / `movix.media._expected_media_observation` | `MediaUriKind`, `ExpectedMediaLocation`, `MediaLocationObservation`, `ExpectedAssetMediaBaselineView`, `MediaObservationOutcome`, `MediaObservationReason`, `AssetObservedMedia`, `ObservedVideoStreamColor`, `AssetUnavailableMedia`, `AssetUnresolvedMedia`, `AssetMediaObservation`, `MediaComparisonPurpose`, `MediaBaselineMismatchCode`, `MediaBaselineUnverified`, `MediaBaselineMatch`, `MediaBaselineChanged`, `MediaBaselineComparison`, `observe_media_target`, `compare_media_revision_signatures`, `adapt_probe_to_expected_media_baseline` | [Expected Media Baseline](media/EXPECTED_MEDIA_BASELINE_V0_1.md)，`tests/media/test_expected_media_observation.py`、`tests/media/test_probe_models.py` |
| async observation owner / `movix.media.observation_owner` | `MediaObservationBatchDelivery`, `MediaObservationBatchRequest`, `MediaObservationBatchSubscription`, `MediaObservationDelivery`, `MediaObservationFailure`, `MediaObservationFailureReason`, `MediaObservationLifecycle`, `MediaObservationOwner`, `MediaObservationRequest`, `MediaObservationScope`, `MediaObservationWorkKey` | [Expected Media Baseline](media/EXPECTED_MEDIA_BASELINE_V0_1.md)，[Media Probe / Import](media/MEDIA_PROBE_IMPORT_V0_1.md)，`tests/media/test_observation_owner.py` |
| representative thumbnail artifact/owner / `movix.media.representative_thumbnail` | `REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION`, `RepresentativeThumbnailArtifact`, `RepresentativeThumbnailDelivery`, `RepresentativeThumbnailOwner`, `RepresentativeThumbnailRequest`, `RepresentativeThumbnailResult`, `RepresentativeThumbnailSubscription` | [Expected Media Baseline §19.6](media/EXPECTED_MEDIA_BASELINE_V0_1.md)，`tests/media/test_representative_thumbnail.py` |
| shared media sample state / `movix.media.sample_state` | `MediaSampleLifecycle`, `MediaSampleState` | [Timeline Filmstrip Sampling](media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)、[Expected Media Baseline §19.6](media/EXPECTED_MEDIA_BASELINE_V0_1.md)，`tests/media/test_representative_thumbnail.py` |
| Timeline filmstrip sampling / `movix.media.timeline_filmstrip` | `TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION`, `TimelineFilmstripOwner`, `TimelineFilmstripSampleArtifact`, `TimelineFilmstripSampleDelivery`, `TimelineFilmstripSampleIdentity`, `TimelineFilmstripSampleRequest`, `TimelineFilmstripSampleResult`, `TimelineFilmstripSampleSubscription` | [Timeline Filmstrip Sampling](media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)，`tests/media/test_timeline_filmstrip.py` |
| Timeline waveform peak sampling / `movix.media.timeline_waveform` | `TIMELINE_WAVEFORM_IMPLEMENTATION_REVISION`, `WAVEFORM_BASE_BUCKET_SAMPLES`, `WAVEFORM_CHUNK_BUCKETS`, `WAVEFORM_CHUNK_SAMPLES`, `AudioWaveformSource`, `TimelineWaveformChunkArtifact`, `TimelineWaveformChunkDelivery`, `TimelineWaveformChunkIdentity`, `TimelineWaveformChunkRequest`, `TimelineWaveformChunkResult`, `TimelineWaveformChunkSubscription`, `TimelineWaveformOwner` | [Timeline Waveform Sampling](media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)，`tests/media/test_timeline_waveform.py` |
| 共享物理 compositor / `movix.media.compositing` | `CanvasCompositorLayer`, `compose_program_canvas_layers`, `encode_native_effect` | [Effects / Compositing Contract §6](effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)，`tests/media/test_program_canvas_compositor.py`、`tests/media/test_effect_compositor.py`、`tests/export/test_shared_compositor_consumption.py`、`tests/export/test_blend_export_backend.py`、`tests/ui/test_preview_blend_pixels.py` |
| 动态贴纸资源 / `movix.media.animation` | `AnimationDocumentProbe`, `AnimationRaster`, `AnimationResourceResolution`, `AnimationResourceResolver`, `AnimationResourceState`, `AnimationStickerRaster`, `animation_resource_resolution`, `probe_animation_document`, `probe_animation_target`, `render_animation_frame`, `render_animation_sticker`, `ANIMATION_RESOURCE_MISSING`, `ANIMATION_RESOURCE_CORRUPT`, `ANIMATION_RESOURCE_UNREADABLE`, `ANIMATION_STICKER_MAX_RASTER_WIDTH` | [Titles / Graphics Contract §12](titles/TITLES_GRAPHICS_CONTRACT_V0_1.md#12-动态贴纸与-lottietgc-uc-003)、[Project JSON v0.16](formats/PROJECT_JSON_V0_16.md)，`tests/media/test_animation_resource.py`、`tests/media/test_animation_graphics_stage.py`、`tests/export/test_animation_sticker_export.py` |
| 共享图文光栅化 / `movix.media.graphics_rendering` | `GraphicsPaint`, `GraphicsPaintReport`, `GraphicsObjectPaint`, `GraphicsPreviewPaint`, `GraphicsFontResolution`, `AnimationStickerRaster`, `graphics_display_raster_size`, `graphics_font_reliability`, `graphics_text_length_ok`, `paint_graphics_on_canvas`, `paint_graphics_preview_on_canvas`, `resolve_graphics_fonts_for_preview` | [Titles / Graphics Contract](titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)，`tests/media/test_graphics_rendering.py` |
| 共享字幕光栅化 / `movix.media.caption_rendering` | `CaptionPaint`, `CaptionPaintReport`, `CaptionFontObservation`, `CaptionFontResolution`, `caption_font_families`, `observe_caption_font`, `caption_missing_glyphs`, `caption_display_raster_size`, `resolve_caption_font_for_preview`, `paint_caption_on_canvas` | [Caption Contract §7/§9](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)、[ADR-0012](adr/0012-caption-text-layout-and-shared-rasterizer.md)，`tests/media/test_caption_rendering.py`、`tests/ui/test_qt_preview_caption_pixels.py` |

上述114项已经从`movix.media`根公开；expected-media observation/comparison、异步owner、shared sample state、representative thumbnail/Timeline filmstrip/Timeline waveform artifact owner与共享物理 compositor的实现分别由对应owner module持有，真实consumer只使用各自的 immutable request/delivery 入口。Core的`ExpectedMediaBaseline`与`PhysicalStreamSignature`不从`movix.media`重新导出；其他probe/import/binding/audio public API保持不变。

## 8. `movix.export`（113）

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| backend / `movix.export.backend` | `ExportBackendRequest`, `ExportReceipt`, `OutputValidationReport`, `PyAVSourceRevisionObserver`, `export_with_pyav`, `inspect_pyav_capability` | [Export Backend](export/EXPORT_BACKEND_V0_1.md)，`tests/export/test_pyav_export_backend.py`，`tests/export/test_export_target_protection.py` |
| target observation / `movix.export.target_observation` | `ExportTargetObservationError`, `ExportTargetObservationErrorCode`, `LocalFilePublicationIssue`, `local_file_matches_current`, `local_file_publication_issue`, `local_file_stale_reason`, `observe_local_file` | [Export Backend §8](export/EXPORT_BACKEND_V0_1.md)，`tests/export/test_export_target_protection.py` |
| publication report / `movix.export.report` | `ExportArtifact`, `ExportArtifactKind`, `ExportCleanupCode`, `ExportPublicationReport` | [Export Backend §8.1](export/EXPORT_BACKEND_V0_1.md)，`tests/export/test_export_publication_report.py` |
| errors / `movix.export.errors` | `ExportBackendError`, `ExportBackendErrorCode`, `ExportBackendErrorDetails`, `ExportPhase`, `ExportPlanError`, `ExportPlanErrorCode`, `ExportPlanErrorDetails` | [Export Plan](export/EXPORT_PLAN_V0_1.md)，[Export Backend](export/EXPORT_BACKEND_V0_1.md) |
| coordinator / `movix.export.coordinator` | `ExportBackendPort`, `ExportCallbacks`, `ExportCoordinator`, `ExportCoordinatorError`, `ExportCoordinatorErrorCode`, `ExportError`, `ExportProgress`, `ExportState`, `ExportStatus`, `PyAVExportBackend` | [Export Coordination](export/EXPORT_COORDINATION_V0_1.md)，`tests/export/test_export_coordinator.py` |
| fake / `movix.export.fakes` | `FakeExportBackend` | [Export Coordination](export/EXPORT_COORDINATION_V0_1.md) |
| plan/model / `movix.export.models` | `AudioOutputWindow`, `AudioRenderSource`, `EXPORT_AUDIO_SAMPLE_RATE`, `EXPORT_PLAN_VERSION`, `ExportAudioSpec`, `ExportChromaSubsampling`, `ExportColorMatrix`, `ExportColorPrimaries`, `ExportColorRange`, `ExportColorTransfer`, `ExportDynamicRange`, `ExportLayerFrameTarget`, `ExportPlan`, `ExportPreset`, `ExportPresetId`, `ExportVideoFrameKind`, `ExportVideoFrameTarget`, `ExportVideoSpec`, `ObservedSourceStream`, `OutputColorContract`, `RenderSegment`, `RenderSource`, `SourceMediaRevision`, `SourceRevisionRequest`, `SourceRevisionSignature`, `SourceStreamRequirement`, `VideoRenderSource` | [Export Plan](export/EXPORT_PLAN_V0_1.md)，`tests/export/test_export_plan.py` |
| planning / `movix.export.planning` | `build_export_plan`, `get_export_preset`, `resolve_export_video_frame`, `video_frame_index_at_or_after` | [Export Plan](export/EXPORT_PLAN_V0_1.md) |
| Program preflight adapter / `movix.export.preflight` | `ExportProgramPreflightResult`, `evaluate_export_program_preflight` | [Program Consumer Preflight / Adapters](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)，`tests/export/test_program_preflight_adapter.py` |
| profiles / `movix.export.profiles` | `EncoderProfileFamily`, `EncoderProfileFamilyId`, `H264LevelPolicy`, `H264_MF_SOFTWARE_CANDIDATE_V1`, `LIBX264_REFERENCE_V1`, `MetadataPolicy`, `NegativeTimestampPolicy`, `ProviderId`, `ProviderVariant`, `RateControlMode`, `STANDARD_H264_SDR_V1`, `STANDARD_H264_SDR_V2`, `SceneCutPolicy`, `SourceColorPolicy`, `StreamTimeBasePolicy`, `TimestampOriginPolicy` | [Export Backend](export/EXPORT_BACKEND_V0_1.md)，[ADR-0002](adr/0002-desktop-export-codec-provider-and-distribution.md) |
| capability resolution / `movix.export.resolving` | `CapabilityIssue`, `CapabilityReport`, `ColorConversionPolicy`, `ExecutionPolicy`, `ResolvedEncodingSpec`, `resolve_encoding_spec` | [Export Backend](export/EXPORT_BACKEND_V0_1.md) |
| source revision / `movix.export.revision` | `SourceRevisionComparison`, `SourceRevisionObserver`, `compare_source_revisions`, `source_revision_signature` | [Export Plan](export/EXPORT_PLAN_V0_1.md)，`tests/export/test_source_revision.py` |
| validation / `movix.export.validation` | `AudioBlockDescriptor`, `SourceColorAssumption`, `SourceColorDecision`, `SourceColorFieldState`, `SourceColorObservation`, `VideoFrameDescriptor`, `validate_audio_block_partition`, `validate_source_color` | [Export Backend](export/EXPORT_BACKEND_V0_1.md)，`tests/export/test_encoding_contract.py` |
| Caption 交付就绪 / `movix.export.caption_delivery` | `CaptionBurnInReadiness`, `CaptionBurnInBlockReason`, `CaptionSidecarReadiness`, `CaptionSidecarBlockReason`, `evaluate_caption_burn_in`, `evaluate_caption_sidecar` | [Caption Contract §10](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)，`tests/export/test_caption_sidecar.py`、`tests/export/test_caption_export_backend.py` |
| SRT sidecar 发布 / `movix.export.caption_sidecar` | `CaptionSidecarPlan`, `CaptionSidecarReceipt`, `build_caption_sidecar_plan`, `export_caption_sidecar` | [Caption Contract §10](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)，`tests/export/test_caption_sidecar.py` |

## 9. `movix.app`

[App Python API Map](app/APP_PYTHON_API_V0_1.md)按当前能力族列出当前公开名称、owner module、详细Contract和测试入口。代码真相仍是`src/movix/app/__init__.py`。

当前公共面属于已公开的ProjectSession、Workspace lifecycle、原生Workspace command state/routing、per-tab source patch / track target session state、preview/playback、media observation planning、strict Media Relink/Replace/Stream Reselect admission、Media Asset removal reference projection、Expected Media baseline projection、direct-manipulation Media Panel drop planning、per-tab record range / 三点四点计划、Caption 命令 payload / SRT 导入候选 / 批量检查与Preview preflight adapter、Clip 复制缓存与 Paste/Duplicate 规划及其转场 admission，以及 application-global Project recovery owner（候选调度、存储、保留、清理、恢复内容交付与恢复请求 `RestoreRecoveredProjectRequest`，见 [Project Recovery](app/PROJECT_RECOVERY_V0_3.md)）。`PasteClipsCommandPayload` 是 Paste/Duplicate 的可选 payload：只有经过 admission 的转场计划才携带它。每标签Project/history由`ProjectSession`拥有，标签/path registry/lifecycle/aggregate Exit/global Export lease由`Workspace`拥有，产品命令只经唯一`WorkspaceCommandRouter`路由；Media Import、Media Relink、Media Replace、Media Stream Reselect与direct-manipulation Add确认值通过同一Router进入ProjectSession；per-tab source patch / track target为session-only状态，不进入Project/history/dirty/revision，也不建立第二Project command bus。私有per-tab runtime、Qt panel/dialog/effect completion及Workspace registry/projection owner都不属于`movix.app`公共面；planning、Relink、Replace、Stream Reselect evaluator与drop plan resolver只在`movix.app`根入口公开并保持纯计算职责。

## 10. UI公共入口

### 10.1 `movix.ui`（25）

| Owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| `movix.ui.intents` | `DeleteClipIntent`, `MoveClipIntent`, `MoveMarkerIntent`, `RippleTrimClipEndIntent`, `RippleTrimClipStartIntent`, `RollTrimIntent`, `SlideClipIntent`, `SlipClipIntent`, `SplitClipIntent`, `TrimClipEndIntent`, `TrimClipStartIntent` | [v0.7 Plan](architecture/MOVIX_V2_V0_7_PLAN.md)，`tests/ui/` |
| `movix.ui.preview` | `PreviewError`, `PreviewErrorKind`, `PreviewFrame`, `PreviewLayerRequest`, `PreviewCreativeLut`, `PreviewRequest`, `PreviewState`, `PreviewStatus`, `PreviewCaptionRequest`, `PreviewStickerRaster` | [v0.8 Plan](architecture/MOVIX_V2_V0_8_PLAN.md)、[Caption Contract §9](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)，`tests/ui/test_qt_preview.py`、`tests/ui/test_qt_preview_caption_pixels.py` |
| `movix.ui._color_editor` | `ClipColorProjection` | [Color Contract](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)，`tests/ui/test_clip_color_semantic.py` |
| `movix.ui._lut_editor` | `ClipLutProjection`, `LutLibraryItem` | [Color Contract §12](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)，`tests/ui/test_qt_clip_lut_semantic.py` |

### 10.2 `movix.ui.viewmodel`（7）

| Owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| `movix.ui.viewmodel.timeline` | `ClipElementView`, `ClipKind`, `ClipView`, `TimeTick`, `TimelineViewModel`, `TrackView` | [Timeline Rendering Architecture](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)，`tests/ui/test_timeline_view_model.py` |
| `movix.ui.viewmodel.time_mapping` | `pixel_x_to_time` | `tests/ui/test_time_mapping.py` |

### 10.3 `movix.ui.qt`（19）

| 能力族 / owner module | 当前公共名称 | 详细Contract与测试 |
| --- | --- | --- |
| re-exported intents / `movix.ui.intents` | `MoveClipIntent`, `TrimClipEndIntent`, `TrimClipStartIntent` | [Timeline Rendering Architecture](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) |
| audio / `movix.ui.qt.audio_playback` | `PyAVAudioDecoderAdapter`, `QtAudioDeviceAdapter`, `QtAudioFormatAttempt`, `QtAudioFormatSelection`, `select_qt_audio_output_format` | [v0.10 Plan](architecture/MOVIX_V2_V0_10_PLAN.md)，`tests/ui/test_qt_audio_playback.py` |
| preview controller / `movix.ui.qt.av_preview_controller` | `QtAVPreviewController` | [A/V Preview](app/AV_PREVIEW_COORDINATION_V0_1.md)，`tests/ui/test_qt_workspace_window.py` |
| preview panel / `movix.ui.qt.preview_panel` | `ReferencePreviewPanel` | [A/V Preview](app/AV_PREVIEW_COORDINATION_V0_1.md)，`tests/ui/test_qt_preview.py`, `tests/ui/test_qt_semantic_theme.py` |
| real media / `movix.ui.qt.real_media` | `PyAVVideoDecoderAdapter`, `QtAVPreviewFrame`, `QtPreviewFrame` | [A/V Preview](app/AV_PREVIEW_COORDINATION_V0_1.md)，`tests/ui/test_qt_real_media.py`, `tests/ui/test_qt_workspace_commands.py`, `tests/ui/test_qt_workspace_window.py` |
| fake media / `movix.ui.qt.fake_media` | `FakeMediaAdapter` | [v0.8 Plan](architecture/MOVIX_V2_V0_8_PLAN.md)，`tests/ui/test_qt_preview.py` |
| export panel / `movix.ui.qt.export_panel` | `ExportPanel` | [Export Coordination](export/EXPORT_COORDINATION_V0_1.md)，`tests/ui/test_qt_workspace_export_runtime.py`, `tests/ui/test_qt_workspace_window.py` |
| 旁白录音设备适配 / `movix.ui.qt.recording_capture` | `QtVoiceoverAudition`, `QtVoiceoverCapturePort`, `select_qt_audio_input_format` | [Voiceover Recording](media/VOICEOVER_RECORDING_V0_1.md)，`tests/ui/test_qt_voiceover_capture.py`、`tests/ui/test_qt_voiceover_semantic.py` |
| Workspace product shell / `movix.ui.qt.product_shell` | `WorkspaceWindow` | [Workspace Lifecycle / Command Delegation](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Desktop UI Foundation §5.4.1：消息弹窗开发接入](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md#541-通用消息弹窗开发接入规则)，`tests/ui/test_qt_workspace_window.py` |

private aggregate Exit dialog、command adapters、Canvas session和NPE test harness即使可从owner module定向导入，也不属于上述公共入口。

## 11. 维护规则

新增、删除、重命名或改变任一公共API时，必须同步检查：

1. owner module及依赖方向；
2. package `__init__.py`的显式导入与`__all__`；
3. 对应详细Contract与契约测试；
4. 本文相应包清单；
5. 若为`movix.app`，同时更新[App Python API Map](app/APP_PYTHON_API_V0_1.md)。

公共导入测试直接验证代码，不解析本文。阶段状态只有实际变化时才更新`PROJECT_CONTEXT.md`。
