"""Core ownership and codec rules of the Sequence cover-frame selection.

The cover is a Sequence-owned persistent *selection* (EDL-UC-001): one exact
Program frame plus the content identity of the published picture and the
program-content digest it was captured from. This suite pins the closed value
rules and the v0.15 document shape; the managed image resource and the
freshness projection are owned by ``movix.app``.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    FrameRate,
    Project,
    ProgramCanvas,
    ProgramSettings,
    SequenceCoverFrame,
    Time,
    TimeRange,
    TrackKind,
    create_cover_content_digest,
    create_project_semantic_snapshot,
)
from movix.core._project_document_fields import ProjectFormatError
from movix.core._project_codec import project_from_dict, project_to_dict
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._clip import Clip, ClipCompositing
from tests.ui.support.composite import video_element


def _project() -> Project:
    project = Project.create(
        name="Cover",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1), ProgramCanvas(1920, 1080, Fraction(1, 1))
        ),
        project_id="project-cover",
        sequence_id="sequence-cover",
        timeline_id="timeline-cover",
    )
    from movix.core import (
        ContainerStreamBinding,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        VideoStream,
    )

    project.add_asset(
        asset_id="asset-cover",
        name="Cover media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, "C:/media/cover.mp4"
        ),
        streams=(
            VideoStream(
                id="video-cover",
                duration=Time.seconds(10),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("video-cover",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    element = video_element(
        "video-cover-element",
        "asset-cover",
        "video-cover",
        duration=Time.seconds(2),
    )
    editor.insert_clip(
        "v1",
        Clip(
            "clip-cover",
            "clip-cover",
            TimeRange(Time.zero(), Time.seconds(2)),
            (element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
    )
    return project


def _cover(frame: Time | None = None) -> SequenceCoverFrame:
    return SequenceCoverFrame(
        frame=Time(12, 25) if frame is None else frame,
        image_sha256="a" * 64,
        image_width=1920,
        image_height=1080,
        content_digest="b" * 64,
    )


def _context() -> ProjectDocumentContext:
    from movix.core import MediaPathFlavor

    return ProjectDocumentContext(
        MediaPathFlavor.WINDOWS, "C:/work/cover.movix.json"
    )


def test_cover_value_rejects_illegal_identities_and_sizes() -> None:
    with pytest.raises(Exception):
        SequenceCoverFrame(
            frame=Time(-1, 25),
            image_sha256="a" * 64,
            image_width=1920,
            image_height=1080,
            content_digest="b" * 64,
        )
    with pytest.raises(Exception):
        SequenceCoverFrame(
            frame=Time.zero(),
            image_sha256="A" * 64,
            image_width=1920,
            image_height=1080,
            content_digest="b" * 64,
        )
    with pytest.raises(Exception):
        SequenceCoverFrame(
            frame=Time.zero(),
            image_sha256="a" * 64,
            image_width=0,
            image_height=1080,
            content_digest="b" * 64,
        )
    with pytest.raises(Exception):
        SequenceCoverFrame(
            frame=Time.zero(),
            image_sha256="a" * 64,
            image_width=1920,
            image_height=1080,
            content_digest="b",
        )


def test_cover_is_sequence_owned_and_never_touches_the_timeline() -> None:
    project = _project()
    before = project.timeline
    duration = project.timeline.duration
    project.set_cover_frame(_cover())
    assert project.sequence.cover_frame == _cover()
    assert project.timeline == before
    assert project.timeline.duration == duration
    project.set_cover_frame(None)
    assert project.sequence.cover_frame is None


def test_capture_must_be_an_exact_program_edit_frame() -> None:
    project = _project()
    with pytest.raises(Exception):
        project.set_cover_frame(_cover(Time(7, 1000)))
    with pytest.raises(Exception):
        project.set_cover_frame(_cover(Time.seconds(3)))
    assert project.sequence.cover_frame is None


def test_cover_round_trips_through_the_v0_15_document() -> None:
    project = _project()
    project.set_cover_frame(_cover())
    document = project_to_dict(project, target_context=_context())
    assert document["schema"] == "movix.project.v0.16"
    assert document["sequence"]["cover_frame"] == {
        "frame": {"value": 12, "timescale": 25},
        "image_sha256": "a" * 64,
        "image_width": 1920,
        "image_height": 1080,
        "content_digest": "b" * 64,
    }
    restored = project_from_dict(document, source_context=_context())
    assert restored.sequence.cover_frame == _cover()
    assert create_project_semantic_snapshot(restored) == (
        create_project_semantic_snapshot(project)
    )


def test_absent_cover_is_encoded_as_null_and_a_missing_field_reads_as_none() -> None:
    project = _project()
    document = project_to_dict(project, target_context=_context())
    assert document["sequence"]["cover_frame"] is None
    del document["sequence"]["cover_frame"]
    restored = project_from_dict(document, source_context=_context())
    assert restored.sequence.cover_frame is None


@pytest.mark.parametrize(
    "mutation",
    [
        {"image_sha256": "zz" * 32},
        {"image_width": 0},
        {"content_digest": "c" * 63},
        {"frame": {"value": 7, "timescale": 1000}},
        {"unknown": 1},
    ],
)
def test_codec_rejects_an_invalid_cover_reference(mutation) -> None:
    project = _project()
    project.set_cover_frame(_cover())
    document = project_to_dict(project, target_context=_context())
    document["sequence"]["cover_frame"].update(mutation)
    with pytest.raises(ProjectFormatError):
        project_from_dict(document, source_context=_context())


def test_a_cover_beyond_the_current_program_end_stays_readable() -> None:
    """A later trim may shorten the Program in front of an existing poster.

    That must remain a readable, explainable selection (reported as stale by the
    app layer), not a document that can no longer be opened.
    """

    project = _project()
    project.set_cover_frame(_cover(Time.seconds(2)))
    editor = project.edit_timeline(project.timeline.id)
    editor.trim_clip_end("clip-cover", Time.seconds(1))
    document = project_to_dict(project, target_context=_context())
    restored = project_from_dict(document, source_context=_context())
    assert restored.sequence.cover_frame == _cover(Time.seconds(2))
    assert restored.timeline.duration == Time.seconds(1)


def test_cover_selection_changes_semantic_snapshot_but_not_content_digest() -> None:
    project = _project()
    baseline = create_project_semantic_snapshot(project)
    content = create_cover_content_digest(project)
    project.set_cover_frame(_cover())
    captured = create_project_semantic_snapshot(project)
    # The selection is Project content (dirty/Save must see it) ...
    assert captured != baseline
    # ... while the content digest a capture binds to excludes the cover itself,
    # so publishing a cover cannot make that cover stale by its own act.
    assert create_cover_content_digest(project) == content
