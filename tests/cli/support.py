"""Shared fixtures for the headless CLI/MCP tests."""

from __future__ import annotations

import os
import shutil
from fractions import Fraction
from pathlib import Path

from movix.core import (
    ClipTransform,
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    ElementKind,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoColorInterpretation,
)
from movix.core._placement import PlacementComponent
from movix.editing import (
    AddTrackEdit,
    PlaceClipsEdit,
    SetMainMediaTrackEdit,
    build_edit_candidate,
)
from movix.media import (
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    media_file_identity,
    probe_local_media,
)

FIXTURE_MEDIA = Path(__file__).parents[1] / "fixtures" / "media" / "preview_25fps.mp4"
MEDIA_NAME = "preview_25fps.mp4"
EDIT_RATE = FrameRate(25, 1)
CANVAS = (1_920, 1_080)
# The 160x96 source is placed with the product's frame-size default.
FIT_SCALE = Fraction(45, 4)


def path_flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def build_two_clip_project(
    directory: Path,
    *,
    project_id: str = "project-cli-fixture",
    name: str = "CLI fixture",
) -> Path:
    """One real Asset cut into two adjacent one-second Clips on one Track."""

    directory.mkdir(parents=True, exist_ok=True)
    media = directory / MEDIA_NAME
    if not media.exists():
        shutil.copy2(FIXTURE_MEDIA, media)
    stat = media.stat()
    probe = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    project = Project.create(
        name=name,
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            EDIT_RATE,
            ProgramCanvas(CANVAS[0], CANVAS[1], Fraction(1, 1)),
        ),
        project_id=project_id,
    )
    import_probed_asset(
        project,
        probe,
        asset_id="asset-ramp",
        name="Ramp",
        semantic_media_target=LocalSemanticMediaTarget(
            path_flavor(),
            str(media.resolve()).replace(os.sep, "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: "stream-ramp-v"},
        confirmed_stream_ids=("stream-ramp-v",),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id="asset-ramp",
            stream_id="stream-ramp-v",
            primaries=ColorPrimaries.BT709,
            transfer=ColorTransfer.BT709,
            matrix=ColorMatrix.BT709,
            range=ColorRange.LIMITED,
            origin=ColorInterpretationOrigin.CONFIRMED,
            confirmed_fields=(
                ColorMetadataField.PRIMARIES,
                ColorMetadataField.TRANSFER,
                ColorMetadataField.MATRIX,
                ColorMetadataField.RANGE,
            ),
            source_size_bytes=stat.st_size,
            source_modified_time_ns=stat.st_mtime_ns,
        )
    )
    transform = ClipTransform(scale=FIT_SCALE)
    project = build_edit_candidate(
        project,
        (
            AddTrackEdit(kind=TrackKind.MEDIA, name="V1", track_id="track-v1"),
            SetMainMediaTrackEdit("track-v1"),
            PlaceClipsEdit(
                components=(
                    _component(
                        "clip1-v",
                        "asset-ramp",
                        "stream-ramp-v",
                        TimeRange(Time.zero(), Time.seconds(1)),
                        transform,
                    ),
                ),
                clip_id="clip1",
                name="First",
                track_id="track-v1",
                at=Time.zero(),
                primary_element_id="clip1-v",
            ),
            PlaceClipsEdit(
                components=(
                    _component(
                        "clip2-v",
                        "asset-ramp",
                        "stream-ramp-v",
                        TimeRange(Time.seconds(1), Time.seconds(1)),
                        transform,
                    ),
                ),
                clip_id="clip2",
                name="Second",
                track_id="track-v1",
                at=Time.seconds(1),
                primary_element_id="clip2-v",
            ),
        ),
    )
    path = directory / "a.movix"
    project.save_json(path)
    return path


def build_full_media_two_asset_project(directory: Path) -> Path:
    """Two Assets of the same file, each consuming its full media duration.

    A centered Cross Dissolve then needs post-cut material from the outgoing
    Clip and pre-cut material for the incoming Clip; both are exhausted, so the
    Project has no material handles for a transition.
    """

    directory.mkdir(parents=True, exist_ok=True)
    media = directory / MEDIA_NAME
    if not media.exists():
        shutil.copy2(FIXTURE_MEDIA, media)
    stat = media.stat()
    probe = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    project = Project.create(
        name="No handles",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            EDIT_RATE,
            ProgramCanvas(CANVAS[0], CANVAS[1], Fraction(1, 1)),
        ),
        project_id="project-cli-no-handles",
    )
    for asset_id, stream_id in (
        ("asset-left", "stream-left-v"),
        ("asset-right", "stream-right-v"),
    ):
        import_probed_asset(
            project,
            probe,
            asset_id=asset_id,
            name=asset_id,
            semantic_media_target=LocalSemanticMediaTarget(
                path_flavor(),
                str(media.resolve()).replace(os.sep, "/"),
            ),
            expected_media_baseline=adapt_probe_to_expected_media_baseline(
                probe,
                file_identity=media_file_identity(stat),
                size_bytes=stat.st_size,
                modified_time_ns=stat.st_mtime_ns,
            ),
            stream_ids={0: stream_id},
            confirmed_stream_ids=(stream_id,),
        )
        project.set_color_interpretation(
            VideoColorInterpretation(
                asset_id=asset_id,
                stream_id=stream_id,
                primaries=ColorPrimaries.BT709,
                transfer=ColorTransfer.BT709,
                matrix=ColorMatrix.BT709,
                range=ColorRange.LIMITED,
                origin=ColorInterpretationOrigin.CONFIRMED,
                confirmed_fields=(
                    ColorMetadataField.PRIMARIES,
                    ColorMetadataField.TRANSFER,
                    ColorMetadataField.MATRIX,
                    ColorMetadataField.RANGE,
                ),
                source_size_bytes=stat.st_size,
                source_modified_time_ns=stat.st_mtime_ns,
            )
        )
    transform = ClipTransform(scale=FIT_SCALE)
    project = build_edit_candidate(
        project,
        (
            AddTrackEdit(kind=TrackKind.MEDIA, name="V1", track_id="track-v1"),
            SetMainMediaTrackEdit("track-v1"),
            PlaceClipsEdit(
                components=(
                    _component(
                        "left-v",
                        "asset-left",
                        "stream-left-v",
                        TimeRange(Time.zero(), Time.seconds(2)),
                        transform,
                    ),
                ),
                clip_id="left",
                name="Left",
                track_id="track-v1",
                at=Time.zero(),
                primary_element_id="left-v",
            ),
            PlaceClipsEdit(
                components=(
                    _component(
                        "right-v",
                        "asset-right",
                        "stream-right-v",
                        TimeRange(Time.zero(), Time.seconds(2)),
                        transform,
                    ),
                ),
                clip_id="right",
                name="Right",
                track_id="track-v1",
                at=Time.seconds(2),
                primary_element_id="right-v",
            ),
        ),
    )
    path = directory / "no-handles.movix"
    project.save_json(path)
    return path


def _component(
    element_id: str,
    asset_id: str,
    stream_id: str,
    source: TimeRange,
    transform: ClipTransform,
) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        asset_id,
        stream_id,
        ElementKind.VIDEO,
        source,
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(2),
        video_transform=transform,
    )


def decode_png(path: Path) -> tuple[int, int, bytes]:
    """Decode one PNG file into tightly packed RGB24 through PyAV."""

    import av

    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        for frame in container.decode(stream):
            rgb = frame.to_rgb()
            return (
                rgb.width,
                rgb.height,
                rgb.to_image().tobytes(),
            )
    raise AssertionError(f"PNG file carried no frame: {path}")


Fraction = Fraction

__all__ = (
    "CANVAS",
    "Fraction",
    "EDIT_RATE",
    "FIXTURE_MEDIA",
    "MEDIA_NAME",
    "build_full_media_two_asset_project",
    "build_two_clip_project",
    "decode_png",
    "path_flavor",
)
