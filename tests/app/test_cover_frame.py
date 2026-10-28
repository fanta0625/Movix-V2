"""Managed cover-frame resource and freshness policy (EDL-UC-001).

The persistent selection is Core-owned; this suite pins the ``movix.app``
resource contract: one content-addressed store, publication before any
reference, verified reads (no silent substitution), and staleness driven by the
program-content digest.
"""

from __future__ import annotations

import hashlib
import zlib
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    CoverFrameError,
    CoverFrameErrorCode,
    CoverFrameImage,
    CoverFrameState,
    CoverFrameStore,
    build_sequence_cover_frame,
    evaluate_cover_frame,
    publish_cover_frame_image,
    read_cover_frame_image,
)
from movix.core import (
    FrameRate,
    create_cover_content_digest,
    Project,
    ProgramCanvas,
    ProgramSettings,
    SequenceCoverFrame,
    Time,
    TimeRange,
    TrackKind,
)

from tests.ui.support.composite import video_element

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _png(width: int, height: int, rgb: tuple[int, int, int] = (12, 34, 56)) -> bytes:
    """Build one minimal valid RGB PNG payload (no Qt, no PyAV)."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            len(payload).to_bytes(4, "big")
            + kind
            + payload
            + zlib.crc32(kind + payload).to_bytes(4, "big")
        )

    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    header = (
        width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + bytes([8, 2, 0, 0, 0])
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _project(*, duration: Fraction = Fraction(2)) -> Project:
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
    stream = _video_stream()
    project.add_asset(
        asset_id="asset-cover",
        name="Cover media",
        semantic_media_target=_local_target(),
        streams=(stream,),
        confirmed_stream_ids=("video-cover",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        _clip(duration=Time.seconds(duration)),
    )
    return project


def _local_target():
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    path = str((_FIXTURES / "preview_25fps.mp4").resolve()).replace(
        "\\", "/"
    )
    return LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, path)


def _video_stream():
    from movix.core import (
        ContainerStreamBinding,
        StreamKind,
        VideoStream,
    )

    return VideoStream(
        id="video-cover",
        duration=Time.seconds(10),
        frame_rate=FrameRate(25, 1),
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
    )


def _clip(*, duration: Time):
    from movix.core import Clip, ClipCompositing

    element = video_element(
        "video-cover-element",
        "asset-cover",
        "video-cover",
        duration=duration,
    )
    return Clip(
        "clip-cover",
        "clip-cover",
        TimeRange(Time.zero(), duration),
        (element,),
        primary_element_id=element.id,
        compositing=ClipCompositing(),
    )


def test_publish_is_content_addressed_and_idempotent(tmp_path: Path) -> None:
    store = CoverFrameStore(tmp_path / "covers")
    payload = _png(8, 4)
    first = publish_cover_frame_image(store, payload)
    second = publish_cover_frame_image(store, payload)
    assert first == second
    assert first.width == 8 and first.height == 4
    assert first.sha256 == hashlib.sha256(payload).hexdigest()
    assert first.byte_size == len(payload)
    assert (tmp_path / "covers" / f"{first.sha256}.png").is_file()
    # No temporary file is left behind after a successful publish.
    assert not list((tmp_path / "covers").glob(".*.tmp"))


def test_publish_rejects_a_payload_that_is_not_a_png(tmp_path: Path) -> None:
    store = CoverFrameStore(tmp_path / "covers")
    with pytest.raises(CoverFrameError) as error:
        store.publish(b"not a png")
    assert error.value.code is CoverFrameErrorCode.INVALID_IMAGE
    assert not (tmp_path / "covers").exists() or not list(
        (tmp_path / "covers").iterdir()
    )


def test_unavailable_store_cannot_publish_a_reference() -> None:
    store = CoverFrameStore(None)
    with pytest.raises(CoverFrameError) as error:
        store.publish(_png(2, 2))
    assert error.value.code is CoverFrameErrorCode.STORE_UNAVAILABLE


def test_missing_and_substituted_images_never_resolve(tmp_path: Path) -> None:
    store = CoverFrameStore(tmp_path / "covers")
    image = publish_cover_frame_image(store, _png(4, 2))
    path = store.path_for(image.sha256)
    assert path is not None
    path.write_bytes(_png(4, 2, (255, 0, 0)))
    with pytest.raises(CoverFrameError) as corrupt:
        store.read(image.sha256, image.width, image.height)
    assert corrupt.value.code is CoverFrameErrorCode.CORRUPT
    assert not store.contains(image.sha256, image.width, image.height)

    path.unlink()
    with pytest.raises(CoverFrameError) as missing:
        store.read(image.sha256, image.width, image.height)
    assert missing.value.code is CoverFrameErrorCode.MISSING


def test_cover_selection_binds_frame_identity_and_state(tmp_path: Path) -> None:
    store = CoverFrameStore(tmp_path / "covers")
    project = _project()
    timestamp = Time(12, 25)
    image = publish_cover_frame_image(store, _png(1920, 1080))
    cover = build_sequence_cover_frame(
        project,
        frame=timestamp,
        image_sha256=image.sha256,
        image_width=image.width,
        image_height=image.height,
        content_digest=create_cover_content_digest(project),
    )
    project.set_cover_frame(cover)
    view = evaluate_cover_frame(project, store)
    assert view is not None and view.is_current
    assert read_cover_frame_image(store, cover) == _png(1920, 1080)

    # Any later program-content edit marks the stored poster stale; the stored
    # picture and the persistent selection are both kept.
    editor = project.edit_timeline(project.timeline.id)
    editor.rename_track("v1", "Renamed after the capture")
    stale = evaluate_cover_frame(project, store)
    assert stale is not None and stale.state is CoverFrameState.STALE
    assert stale.cover == cover
    assert read_cover_frame_image(store, cover) == _png(1920, 1080)

    # Losing the resource is reported explicitly, not silently ignored.
    store.path_for(cover.image_sha256).unlink()
    unavailable = evaluate_cover_frame(project, store)
    assert unavailable is not None
    assert unavailable.state is CoverFrameState.UNAVAILABLE


def test_no_cover_is_reported_as_no_selection(tmp_path: Path) -> None:
    store = CoverFrameStore(tmp_path / "covers")
    project = _project()
    assert evaluate_cover_frame(project, store) is None
    assert project.sequence.cover_frame is None


def test_cover_capture_requires_an_aligned_program_frame() -> None:
    project = _project()
    with pytest.raises(Exception):
        project.set_cover_frame(
            SequenceCoverFrame(
                frame=Time(7, 1000),
                image_sha256="a" * 64,
                image_width=1920,
                image_height=1080,
                content_digest="b" * 64,
            )
        )
    assert project.sequence.cover_frame is None


def test_cover_image_identity_rejects_a_malformed_digest() -> None:
    with pytest.raises(ValueError):
        CoverFrameImage("not-a-digest", 4, 4, 4)
    with pytest.raises(ValueError):
        CoverFrameImage("a" * 64, 0, 4, 4)


def test_a_candidate_never_borrows_the_current_projects_identity() -> None:
    """A capture-time digest must still describe the Project to be committed.

    Re-deriving the digest at confirmation time would silently re-label an
    older picture as the current Program content; the builder therefore refuses
    a digest that no longer matches instead of minting a fresh one.
    """

    project = _project()
    captured = create_cover_content_digest(project)
    project.edit_timeline(project.timeline.id).rename_track(
        "v1", "Renamed after the capture"
    )
    with pytest.raises(CoverFrameError) as error:
        build_sequence_cover_frame(
            project,
            frame=Time(12, 25),
            image_sha256="a" * 64,
            image_width=1920,
            image_height=1080,
            content_digest=captured,
        )
    assert error.value.code is CoverFrameErrorCode.CANDIDATE_STALE
    # Zero side effects: nothing was written and no cover exists.
    assert project.sequence.cover_frame is None


def test_a_current_candidate_keeps_its_captured_identity(
    tmp_path: Path,
) -> None:
    project = _project()
    captured = create_cover_content_digest(project)
    cover = build_sequence_cover_frame(
        project,
        frame=Time(12, 25),
        image_sha256="a" * 64,
        image_width=1920,
        image_height=1080,
        content_digest=captured,
    )
    assert cover.content_digest == captured
    project.set_cover_frame(cover)
    view = evaluate_cover_frame(
        project, CoverFrameStore(tmp_path / "covers")
    )
    # The image resource is absent here, but the stored selection is the exact
    # captured one and is reported as an unavailable resource, not re-minted.
    assert view is not None
    assert view.cover == cover
    assert view.state is CoverFrameState.UNAVAILABLE
