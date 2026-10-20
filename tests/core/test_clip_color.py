"""Core Clip color adjustments, input interpretation and Program intent."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    Clip,
    ClipColorAdjustments,
    ClipCompositing,
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramColorIntent,
    ProgramSettings,
    ProjectDocumentContext,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoColorInterpretation,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.core._clip import AudioElement, VideoElement
from movix.core._clip_edit import split_clip
from movix.core._detach import detach_clip_elements
from movix.core._project_codec import PROJECT_JSON_V10_SCHEMA


def _project() -> Project:
    project = Project.create(
        name="Color",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25), ProgramCanvas(320, 180, Fraction(1))
        ),
        project_id="project-color",
        sequence_id="sequence-color",
        timeline_id="timeline-color",
    )
    project.add_asset(
        asset_id="asset-color",
        name="Source",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, "C:/media/color.mp4"
        ),
        streams=(
            VideoStream(
                id="video-color",
                duration=Time.seconds(10),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            VideoStream(
                id="video-other",
                duration=Time.seconds(10),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(2, StreamKind.VIDEO, 3),
            ),
            AudioStream(
                id="audio-color",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline("timeline-color")
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        Clip(
            "clip-color",
            "Clip",
            TimeRange(Time.zero(), Time.seconds(2)),
            (
                VideoElement(
                    "element-video",
                    "asset-color",
                    "video-color",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                    ConformPolicy.NONE,
                ),
                AudioElement(
                    "element-audio",
                    "asset-color",
                    "audio-color",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                    ConformPolicy.NONE,
                ),
            ),
            primary_element_id="element-video",
            compositing=ClipCompositing(),
        ),
    )
    return project


def _replace_color(project: Project, color: ClipColorAdjustments) -> Clip:
    editor = project.edit_timeline(project.timeline.id)
    clip = project.timeline.get_clip("clip-color")
    editor.remove_clip(clip.id)
    return editor.insert_clip(
        "v1",
        Clip(
            clip.id,
            clip.name,
            clip.timeline_range,
            clip.elements,
            primary_element_id=clip.primary_element_id,
            compositing=clip.compositing,
            color=color,
        ),
    )


def test_default_grading_is_neutral_and_exact() -> None:
    color = ClipColorAdjustments()

    assert color.is_neutral
    assert color.exposure_stops == Fraction(0)
    assert color.contrast == Fraction(1)
    assert color.temperature_kelvin == Fraction(6500)
    assert color.tint == Fraction(0)
    assert color.saturation == Fraction(1)
    assert ClipColorAdjustments(exposure_stops=Fraction(1)).is_neutral is False


@pytest.mark.parametrize(
    "kwargs",
    (
        {"exposure_stops": Fraction(6)},
        {"exposure_stops": Fraction(-6)},
        {"contrast": Fraction(-1, 10)},
        {"contrast": Fraction(3)},
        {"temperature_kelvin": Fraction(1999)},
        {"temperature_kelvin": Fraction(10001)},
        {"tint": Fraction(101)},
        {"saturation": Fraction(-1, 10)},
        {"saturation": Fraction(3)},
        {"contrast": 1.0},
        {"exposure_stops": True},
    ),
)
def test_grading_rejects_out_of_range_or_inexact_values(kwargs) -> None:
    with pytest.raises((CoreError, TypeError, ValueError)):
        ClipColorAdjustments(**kwargs)


def test_clip_with_video_always_owns_neutral_grading() -> None:
    clip = _project().timeline.get_clip("clip-color")

    assert clip.color == ClipColorAdjustments()
    assert clip.color.is_neutral


def test_clip_without_video_cannot_carry_grading() -> None:
    with pytest.raises(CoreError):
        Clip(
            "audio-only",
            "Audio",
            TimeRange(Time.zero(), Time.seconds(1)),
            (
                AudioElement(
                    "element-audio",
                    "asset-color",
                    "audio-color",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    TimeRange(Time.zero(), Time.seconds(1)),
                    ConformPolicy.NONE,
                ),
            ),
            primary_element_id="element-audio",
            color=ClipColorAdjustments(),
        )


def test_program_color_intent_rejects_full_range_delivery() -> None:
    with pytest.raises(CoreError):
        ProgramColorIntent(output_range=ColorRange.FULL)


def test_program_color_intent_is_persisted_with_program_settings() -> None:
    project = _project()

    assert project.sequence.program_settings.color_intent == ProgramColorIntent()
    assert project.sequence.program_settings.color_intent.is_first_generation
    context = ProjectDocumentContext(MediaPathFlavor.WINDOWS, "C:/p/p.movix")
    document = project.to_dict(target_context=context)
    assert document["schema"] == PROJECT_JSON_V10_SCHEMA
    assert document["sequence"]["program_settings"]["color_intent"] == {
        "primaries": "bt709",
        "transfer": "bt709",
        "matrix": "bt709",
        "output_range": "limited",
    }
    restored = Project.from_dict(document, source_context=context)
    assert restored.sequence.program_settings.color_intent == ProgramColorIntent()


def test_interpretation_requires_consistent_origin_and_fields() -> None:
    with pytest.raises(CoreError):
        VideoColorInterpretation(
            "asset-color",
            "video-color",
            origin=ColorInterpretationOrigin.DERIVED,
            confirmed_fields=(ColorMetadataField.RANGE,),
        )
    with pytest.raises(CoreError):
        VideoColorInterpretation(
            "asset-color",
            "video-color",
            origin=ColorInterpretationOrigin.CONFIRMED,
        )
    confirmed = VideoColorInterpretation(
        "asset-color",
        "video-color",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=(
            ColorMetadataField.TRANSFER,
            ColorMetadataField.RANGE,
        ),
        source_size_bytes=10,
        source_modified_time_ns=20,
    )
    assert confirmed.confirmed_fields == (
        ColorMetadataField.RANGE,
        ColorMetadataField.TRANSFER,
    )


def test_project_persists_and_removes_one_interpretation_per_stream() -> None:
    project = _project()
    interpretation = VideoColorInterpretation(
        "asset-color",
        "video-color",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=(ColorMetadataField.RANGE,),
        source_size_bytes=10,
        source_modified_time_ns=20,
    )
    project.set_color_interpretation(interpretation)

    assert (
        project.get_color_interpretation("asset-color", "video-color")
        == interpretation
    )
    assert project.get_color_interpretation("asset-color", "video-other") is None
    with pytest.raises(CoreError):
        project.set_color_interpretation(
            VideoColorInterpretation("asset-color", "missing-stream")
        )
    removed = project.remove_color_interpretation(
        "asset-color", "video-color"
    )
    assert removed == interpretation
    assert project.get_color_interpretation("asset-color", "video-color") is None


def test_codec_round_trips_clip_color_and_interpretation() -> None:
    project = _project()
    _replace_color(
        project,
        ClipColorAdjustments(
            exposure_stops=Fraction(1, 2),
            contrast=Fraction(5, 4),
            temperature_kelvin=Fraction(7200),
            tint=Fraction(-12),
            saturation=Fraction(3, 2),
        ),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            "asset-color",
            "video-color",
            origin=ColorInterpretationOrigin.CONFIRMED,
            confirmed_fields=(ColorMetadataField.RANGE,),
            source_size_bytes=10,
            source_modified_time_ns=20,
        )
    )
    context = ProjectDocumentContext(MediaPathFlavor.WINDOWS, "C:/p/p.movix")
    restored = Project.from_dict(
        project.to_dict(target_context=context), source_context=context
    )

    assert restored.timeline.get_clip("clip-color").color == (
        project.timeline.get_clip("clip-color").color
    )
    assert restored.color_interpretations == project.color_interpretations
    interpretation = restored.color_interpretations[0]
    assert interpretation.range is ColorRange.LIMITED
    assert interpretation.matrix is ColorMatrix.BT709
    assert interpretation.primaries is ColorPrimaries.BT709
    assert interpretation.transfer is ColorTransfer.BT709


def test_clip_document_without_color_reads_neutral() -> None:
    project = _project()
    context = ProjectDocumentContext(MediaPathFlavor.WINDOWS, "C:/p/p.movix")
    document = project.to_dict(target_context=context)
    for item in document["timeline"]["tracks"][0]["items"]:
        item.pop("color", None)
    restored = Project.from_dict(document, source_context=context)
    assert restored.timeline.get_clip("clip-color").color.is_neutral


def test_structural_edits_preserve_or_drop_color_by_video_presence() -> None:
    project = _project()
    graded = _replace_color(
        project, ClipColorAdjustments(exposure_stops=Fraction(1))
    )

    left, right = split_clip(
        graded,
        at=graded.timeline_range.start + Time.seconds(1),
        new_clip_id="clip-color-right",
        new_element_ids=("right-video", "right-audio"),
    )
    assert left.color == graded.color
    assert right.color == graded.color

    detached = detach_clip_elements(
        graded,
        ("element-audio",),
        new_clip_ids=("detached-audio",),
    )
    assert detached.remaining is not None
    assert detached.remaining.color == graded.color
    assert detached.detached[0].color is None


def test_neutral_resubmission_is_a_formal_no_op_transaction() -> None:
    from movix.editing import SetClipColorEdit
    from movix.editing._edits import build_transaction_for_operations

    project = _project()
    transaction = build_transaction_for_operations(
        project=project,
        session_id="session",
        expected_project_revision=0,
        operations=(
            SetClipColorEdit("clip-color", ClipColorAdjustments()),
        ),
        name="Neutral grading",
    )
    assert transaction.changes.is_no_op
    graded = build_transaction_for_operations(
        project=project,
        session_id="session",
        expected_project_revision=0,
        operations=(
            SetClipColorEdit(
                "clip-color",
                ClipColorAdjustments(exposure_stops=Fraction(1)),
            ),
        ),
        name="Graded",
    )
    assert not graded.changes.is_no_op


def test_semantic_snapshot_changes_with_grading_and_interpretation() -> None:
    project = _project()
    before = create_project_semantic_snapshot(project)
    _replace_color(project, ClipColorAdjustments(saturation=Fraction(0)))
    after = create_project_semantic_snapshot(project)
    assert before.sha256 != after.sha256

    project.set_color_interpretation(
        VideoColorInterpretation("asset-color", "video-color")
    )
    final = create_project_semantic_snapshot(project)
    assert final.sha256 != after.sha256
