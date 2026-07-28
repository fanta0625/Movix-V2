from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from movix.core import (
    AudioStream,
    FrameRate,
    MediaClip,
    TextClip,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._legacy_v02_materialization import (
    LegacyV02SequenceProgramCandidate,
)
from movix.core._sequence_program_mutation import replace_program_settings

from ._snapshots import FrozenJSONDict, freeze_json


@dataclass(frozen=True, slots=True)
class ProjectSemanticSnapshot:
    """Complete immutable semantics for the private Sequence/Program candidate."""

    value: tuple[object, ...]


def clone_project_candidate(
    candidate: LegacyV02SequenceProgramCandidate,
) -> LegacyV02SequenceProgramCandidate:
    """Build a fully validated candidate with no writable Project aliases."""
    return replace_program_settings(
        candidate=candidate,
        project_id=candidate.project_id,
        sequence_id=candidate.sequence_id,
        timeline_id=candidate.timeline_id,
        before_program_settings=candidate.program_settings,
        after_program_settings=candidate.program_settings,
    )


def project_semantic_snapshot(
    candidate: LegacyV02SequenceProgramCandidate,
) -> ProjectSemanticSnapshot:
    """Project every persistent candidate domain into deeply immutable values."""
    if not isinstance(candidate, LegacyV02SequenceProgramCandidate):
        raise TypeError("candidate must be a LegacyV02SequenceProgramCandidate")

    project = candidate.project
    assets = tuple(
        (
            asset.id,
            asset.name,
            asset.uri,
            _metadata(asset.metadata),
            tuple(_stream_semantics(stream) for stream in asset.streams),
        )
        for asset in project.assets
    )
    timelines = tuple(
        (
            timeline.id,
            timeline.name,
            _rate(timeline.edit_rate),
            _metadata(timeline.metadata),
            tuple(
                (
                    track.id,
                    track.name,
                    track.kind.value,
                    _metadata(track.metadata),
                    tuple(_item_semantics(item) for item in track.items),
                )
                for track in timeline.tracks
            ),
            tuple(
                (link.id, link.video_clip_id, link.audio_clip_id)
                for link in timeline.av_clip_links
            ),
        )
        for timeline in project.timelines
    )
    model = (
        tuple(
            (
                sequence.id,
                sequence.name,
                sequence.timeline_id,
                _settings_semantics(sequence.program_settings),
            )
            for sequence in candidate.model.sequences
        ),
        tuple(candidate.model.timeline_graph_ids),
    )
    return ProjectSemanticSnapshot(
        (
            project.id,
            project.name,
            _metadata(project.metadata),
            assets,
            timelines,
            project.main_timeline_id,
            model,
            candidate.project_id,
            candidate.sequence_id,
            candidate.timeline_id,
            _settings_semantics(candidate.program_settings),
        )
    )


def _metadata(value: object) -> FrozenJSONDict:
    frozen = freeze_json(dict(value))  # type: ignore[arg-type]
    if not isinstance(frozen, FrozenJSONDict):
        raise AssertionError("Core metadata must be a JSON object")
    return frozen


def _time(value: Time | None) -> tuple[int, int] | None:
    if value is None:
        return None
    fraction = value.to_fraction()
    return (fraction.numerator, fraction.denominator)


def _range(value: TimeRange) -> tuple[tuple[int, int], tuple[int, int]]:
    start = _time(value.start)
    duration = _time(value.duration)
    if start is None or duration is None:
        raise AssertionError("TimeRange values cannot be None")
    return (start, duration)


def _rate(value: FrameRate | None) -> tuple[int, int] | None:
    if value is None:
        return None
    fraction = Fraction(value.numerator, value.denominator)
    return (fraction.numerator, fraction.denominator)


def _binding(value: object) -> tuple[object, ...] | None:
    if value is None:
        return None
    return (
        value.container_stream_index,  # type: ignore[attr-defined]
        value.kind.value,  # type: ignore[attr-defined]
        value.format_stream_id,  # type: ignore[attr-defined]
    )


def _stream_semantics(stream: object) -> tuple[object, ...]:
    if isinstance(stream, VideoStream):
        return (
            "video",
            stream.id,
            _time(stream.duration),
            _time(stream.presentation_offset),
            _rate(stream.frame_rate),
            stream.frame_rate_mode.value,
            (
                stream.display_transform.rotation_degrees_cw,
                stream.display_transform.mirrored_horizontally,
            ),
            _binding(stream.binding),
            _metadata(stream.metadata),
        )
    if isinstance(stream, AudioStream):
        return (
            "audio",
            stream.id,
            _time(stream.duration),
            _time(stream.presentation_offset),
            stream.sample_rate,
            _binding(stream.binding),
            _metadata(stream.metadata),
        )
    raise TypeError("candidate contains an unsupported AssetStream")


def _item_semantics(item: object) -> tuple[object, ...]:
    if isinstance(item, MediaClip):
        return (
            "media",
            item.id,
            item.name,
            item.asset_id,
            item.stream_id,
            _range(item.source_range),
            _range(item.timeline_range),
            item.conform.value,
            _metadata(item.metadata),
        )
    if isinstance(item, TextClip):
        return (
            "text",
            item.id,
            item.name,
            item.text,
            _range(item.timeline_range),
            _metadata(item.metadata),
        )
    raise TypeError("candidate contains an unsupported Timeline item")


def _settings_semantics(settings: object) -> tuple[object, ...]:
    edit_rate = settings.edit_rate  # type: ignore[attr-defined]
    canvas = settings.canvas  # type: ignore[attr-defined]
    pixel_aspect_ratio = Fraction(canvas.pixel_aspect_ratio)
    return (
        _rate(edit_rate),
        canvas.width_pixels,
        canvas.height_pixels,
        (pixel_aspect_ratio.numerator, pixel_aspect_ratio.denominator),
    )
