"""Tests for per-tab source patch and track target session state."""

from __future__ import annotations
from tests.core.support import insert_av_clip

import pytest

from movix.app import target_patch as target_patch_module
from movix.app.target_patch import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    SourcePatch,
    TargetPatchBlockerCode,
    TargetPatchSession,
    TargetTrackView,
    TrackTargetState,
)
from movix.core import Time, TimeRange, TrackKind


def _range(start: int, duration: int) -> TimeRange:
    return TimeRange(start=Time(start, 1), duration=Time(duration, 1))


def _track(
    track_id: str,
    kind: TrackKind,
    ordinal: int,
    *,
    locked: bool = False,
) -> TargetTrackView:
    return TargetTrackView(
        track_id=track_id,
        kind=kind,
        ordinal=ordinal,
        locked=locked,
    )


def _video_track(
    track_id: str = "v1",
    ordinal: int = 0,
    *,
    locked: bool = False,
    is_main: bool = False,
):
    return _media_track(
        track_id, ordinal, locked=locked, is_main=is_main
    )


def _audio_track(
    track_id: str = "a1",
    ordinal: int = 1,
    *,
    locked: bool = False,
    is_main: bool = False,
):
    return _media_track(
        track_id, ordinal, locked=locked, is_main=is_main
    )


def _media_track(
    track_id: str = "m1",
    ordinal: int = 0,
    *,
    locked: bool = False,
    is_main: bool = False,
):
    return TargetTrackView(
        track_id=track_id,
        kind=TrackKind.MEDIA,
        ordinal=ordinal,
        locked=locked,
        is_main=is_main,
    )


def _av_availability(
    *,
    asset_id: str = "asset-1",
    video_ready: bool = True,
    audio_ready: bool = True,
    common_range: TimeRange | None = None,
    source_range: TimeRange | None = None,
    video_streams: tuple[str, ...] = ("sv",),
    audio_streams: tuple[str, ...] = ("sa",),
    selected_audio: str | None = None,
    stream_ranges: tuple[tuple[str, TimeRange], ...] | None = None,
) -> SourceAvailability:
    default_range = common_range if common_range is not None else _range(0, 10)
    if stream_ranges is None:
        ranges = [(sid, default_range) for sid in video_streams]
        ranges.extend((sid, default_range) for sid in audio_streams)
        stream_ranges = tuple(ranges)

    return SourceAvailability(
        asset_id=asset_id,
        components=(
            SourceComponent(
                component=PatchComponent.VIDEO,
                stream_ids=video_streams,
                selected_stream_id=None,
                ready=video_ready,
            ),
            SourceComponent(
                component=PatchComponent.AUDIO,
                stream_ids=audio_streams,
                selected_stream_id=selected_audio,
                ready=audio_ready,
            ),
        ),
        common_range=default_range,
        source_range=source_range,
        stream_ranges=stream_ranges,
    )


# ---------------------------------------------------------------------------
# Track target set
# ---------------------------------------------------------------------------


def test_track_target_toggle_and_no_op() -> None:
    session = TargetPatchSession()
    initial = session.revision

    session.toggle_track_target(TrackKind.MEDIA, "v1")
    assert session.track_target_ids(TrackKind.MEDIA) == ("v1",)
    assert session.revision == initial + 1

    session.toggle_track_target(TrackKind.MEDIA, "v2")
    assert session.track_target_ids(TrackKind.MEDIA) == ("v1", "v2")

    # Toggling an existing target removes it (cancel behavior).
    session.toggle_track_target(TrackKind.MEDIA, "v1")
    assert session.track_target_ids(TrackKind.MEDIA) == ("v2",)

    # A no-op clear/toggle does not bump the session revision.
    session.clear_track_targets(TrackKind.MEDIA)
    assert session.track_target_ids(TrackKind.MEDIA) == ()
    revision = session.revision
    cleared = session.clear_track_targets()
    assert cleared.is_empty()
    assert session.revision == revision


def test_track_target_state_value_semantics() -> None:
    state = TrackTargetState()
    assert state.track_ids_for(TrackKind.MEDIA) == ()
    assert not state.is_target("v1")

    state = state.with_toggled(TrackKind.MEDIA, "a1")
    assert state.is_target("a1")
    assert not state.is_target("v1")

    with pytest.raises(ValueError):
        state.with_toggled(TrackKind.SUBTITLE, "s1")  # type: ignore[attr-defined]

    with pytest.raises(ValueError):
        TrackTargetState(media_track_ids=("m1", "m1"))


# ---------------------------------------------------------------------------
# Source patch defaults (TE-REQ-021A)
# ---------------------------------------------------------------------------


def test_default_linked_av_patch_maps_to_single_target_tracks() -> None:
    session = TargetPatchSession()
    availability = _av_availability()
    # The main Media Track is the single default target for both components.
    tracks = (_video_track("v1", is_main=True), _audio_track("a1"))

    applied = session.apply_default_patches(availability, tracks=tracks)
    assert {patch.component for patch in applied} == {
        PatchComponent.VIDEO,
        PatchComponent.AUDIO,
    }
    assert session.patch("asset-1", PatchComponent.VIDEO).target_track_id == "v1"
    assert session.patch("asset-1", PatchComponent.AUDIO).target_track_id == "v1"

    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=3, expected_revision=3
    )
    assert evaluation.is_ready
    assert evaluation.blockers == ()
    assert evaluation.effective_range == _range(0, 10)


def test_default_patch_respects_explicit_single_track_target() -> None:
    session = TargetPatchSession()
    session.toggle_track_target(TrackKind.MEDIA, "v2")
    tracks = (
        _video_track("v1", 0),
        _video_track("v2", 1),
        _audio_track("a1", 2),
        _audio_track("a2", 3),
    )
    session.apply_default_patches(_av_availability(), tracks=tracks)
    assert session.patch("asset-1", PatchComponent.VIDEO).target_track_id == "v2"
    assert session.patch("asset-1", PatchComponent.AUDIO).target_track_id == "v2"


def test_default_patch_does_not_guess_multiple_audio() -> None:
    session = TargetPatchSession()
    availability = _av_availability(audio_streams=("sa1", "sa2"))
    tracks = (_video_track("v1"), _audio_track("a1"))

    applied = session.apply_default_patches(availability, tracks=tracks)
    # An ambiguous source component suppresses the whole linked A/V default;
    # nothing is guessed and the caller must patch explicitly.
    assert applied == ()
    assert session.patch("asset-1", PatchComponent.AUDIO) is None
    assert session.patch("asset-1", PatchComponent.VIDEO) is None

    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.PATCH_DISABLED)


def test_multiple_unlocked_tracks_do_not_default_to_first_track() -> None:
    session = TargetPatchSession()
    availability = _av_availability()
    # Two unlocked video tracks, one unlocked audio track.
    tracks = (
        _video_track("v1", 0),
        _video_track("v2", 1),
        _audio_track("a1", 2),
    )
    # Target resolution rule (§28.4): multiple unlocked compatible tracks must NOT
    # auto-pick the first track; both components stay incomplete without an
    # explicit choice or a main Track.
    assert session.default_target_for(PatchComponent.VIDEO, tracks) is None
    assert session.default_target_for(PatchComponent.AUDIO, tracks) is None

    applied = session.apply_default_patches(availability, tracks=tracks)
    # Both defaults are enabled without a target.
    video_patch = session.patch("asset-1", PatchComponent.VIDEO)
    audio_patch = session.patch("asset-1", PatchComponent.AUDIO)
    assert video_patch is not None and video_patch.enabled and video_patch.target_track_id is None
    assert audio_patch is not None and audio_patch.enabled and audio_patch.target_track_id is None

    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.PATCH_TARGET_MISSING)
    assert not evaluation.is_ready

    # Exactly one explicit target toggled -> auto-resolves that target.
    session.toggle_track_target(TrackKind.MEDIA, "v2")
    assert session.default_target_for(PatchComponent.VIDEO, tracks) == "v2"

    # Explicitly mapping both components to v2 resolves the blocker.
    session.set_patch_target("asset-1", PatchComponent.VIDEO, "v2")
    session.set_patch_target("asset-1", PatchComponent.AUDIO, "v2")
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready
    assert evaluation.blockers == ()


def test_composite_media_default_prefers_the_main_media_track() -> None:
    """ADR-0008: multiple Media Tracks resolve to the declared main identity.

    ``default_target_for`` deliberately does not pick the first Track; the
    persistent ``main_media_track_id`` is the documented default. Without a
    usable main identity the target stays ambiguous and is rejected.
    """

    session = TargetPatchSession()
    # Two Media Tracks, exactly one of which is the persistent main identity.
    tracks = (
        _media_track("m1", 0, is_main=True),
        _media_track("m2", 1),
    )
    assert session.default_target_for(PatchComponent.VIDEO, tracks) == "m1"
    assert session.default_target_for(PatchComponent.AUDIO, tracks) == "m1"

    # No main identity: multiple unlocked Media Tracks stay ambiguous.
    ambiguous = (_media_track("m1", 0), _media_track("m2", 1))
    assert session.default_target_for(PatchComponent.VIDEO, ambiguous) is None
    assert session.default_target_for(PatchComponent.AUDIO, ambiguous) is None

    # A locked main identity cannot be the default, and two other unlocked
    # Media Tracks do not silently become the first Track.
    locked_main = (
        _media_track("m1", 0, is_main=True, locked=True),
        _media_track("m2", 1),
        _media_track("m3", 2),
    )
    assert session.default_target_for(PatchComponent.VIDEO, locked_main) is None


def test_stream_identity_on_patch_clears_stream_ambiguous() -> None:
    session = TargetPatchSession()
    availability = _av_availability(audio_streams=("sa1", "sa2"))
    tracks = (_video_track("v1"), _audio_track("a1"))

    # Initially ambiguous -> patch has no stream -> STREAM_AMBIGUOUS blocker.
    session.enable_patch("asset-1", PatchComponent.AUDIO, target_track_id="a1")
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.STREAM_AMBIGUOUS)
    assert not evaluation.is_ready

    # User explicitly chooses stream sa2 -> stream identity set on patch -> blocker cleared.
    patch = session.set_patch_stream("asset-1", PatchComponent.AUDIO, "sa2")
    assert patch.stream_id == "sa2"
    assert patch.is_complete

    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert not evaluation.has_blocker(TargetPatchBlockerCode.STREAM_AMBIGUOUS)
    assert evaluation.is_ready


def test_provable_stream_range_ready_even_if_common_range_is_none() -> None:
    session = TargetPatchSession()
    # Even if external common_range is None, a single enabled component with a provable
    # stream range dynamically evaluates its common range and is ready immediately.
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),),
        common_range=None,
        stream_ranges=(("sv", _range(0, 10)),),
    )
    tracks = (_video_track("v1"),)
    session.enable_patch(
        "asset-1", PatchComponent.VIDEO, target_track_id="v1", stream_id="sv"
    )

    # Legitimate input with provable stream range must be ready without explicit marks
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready is True
    assert evaluation.effective_range == _range(0, 10)
    assert evaluation.blockers == ()

    # User marks In and Out in Source Monitor -> with_source_range strictly overrides it
    marked_range = _range(1, 4)
    with_range = availability.with_source_range(marked_range)
    evaluation_marked = session.evaluate(
        with_range, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation_marked.is_ready is True
    assert evaluation_marked.effective_range == marked_range
    assert evaluation_marked.blockers == ()

    session = TargetPatchSession()
    availability = _av_availability(
        audio_streams=("sa1", "sa2"), selected_audio="sa2"
    )
    tracks = (_video_track("v1", is_main=True), _audio_track("a2", 1))
    applied = session.apply_default_patches(availability, tracks=tracks)
    assert {patch.component for patch in applied} == {
        PatchComponent.VIDEO,
        PatchComponent.AUDIO,
    }
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready


def test_no_common_range_blocks_and_does_not_default() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),
            SourceComponent(PatchComponent.AUDIO, ("sa",), None, True),
        ),
        common_range=None,
        stream_ranges=(("sv", _range(0, 5)), ("sa", _range(10, 5))),
    )
    tracks = (_video_track("v1"), _audio_track("a1"))
    assert session.apply_default_patches(availability, tracks=tracks) == ()
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.PATCH_DISABLED)


# ---------------------------------------------------------------------------
# Single-component patches
# ---------------------------------------------------------------------------


def test_video_only_patch_is_ready() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),),
        common_range=_range(0, 5),
        stream_ranges=(("sv", _range(0, 5)),),
    )
    tracks = (_video_track("v1", is_main=True), _audio_track("a1"))
    session.apply_default_patches(availability, tracks=tracks)
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready
    video_patch = session.patch("asset-1", PatchComponent.VIDEO)
    assert video_patch is not None and video_patch.is_complete
    assert session.patch("asset-1", PatchComponent.AUDIO) is None


def test_audio_only_patch_is_ready() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.AUDIO, ("sa",), None, True),),
        common_range=_range(0, 5),
        stream_ranges=(("sa", _range(0, 5)),),
    )
    tracks = (_video_track("v1", is_main=True), _audio_track("a1"))
    applied = session.apply_default_patches(availability, tracks=tracks)
    assert [patch.component for patch in applied] == [PatchComponent.AUDIO]
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready


def test_explicit_video_only_after_disabling_audio() -> None:
    session = TargetPatchSession()
    availability = _av_availability()
    tracks = (_video_track("v1", is_main=True), _audio_track("a1"))
    session.apply_default_patches(availability, tracks=tracks)
    session.disable_patch("asset-1", PatchComponent.AUDIO)

    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready
    enabled = tuple(item for item in evaluation.patches if item.enabled)
    assert [item.component for item in enabled] == [PatchComponent.VIDEO]


# ---------------------------------------------------------------------------
# Multiple / incompatible / locked targets
# ---------------------------------------------------------------------------


def test_multiple_compatible_targets_require_explicit_patch_target() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),),
        common_range=_range(0, 5),
        stream_ranges=(("sv", _range(0, 5)),),
    )
    # Two candidate video targets, but no explicit target selected.
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    tracks = (_video_track("v1", 0), _video_track("v2", 1))
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.PATCH_TARGET_MISSING)

    # Explicit target resolves it.
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v2")
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.is_ready


def test_no_compatible_target_is_structured_blocker() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),),
        common_range=_range(0, 5),
        stream_ranges=(("sv", _range(0, 5)),),
    )
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    # Only a Subtitle Track exists; no MEDIA Track can accept the component.
    tracks = (
        TargetTrackView(
            track_id="s1",
            kind=TrackKind.SUBTITLE,
            ordinal=0,
            locked=False,
        ),
    )
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.NO_COMPATIBLE_TARGET)


def test_incompatible_target_is_not_found() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),),
        common_range=_range(0, 5),
        stream_ranges=(("sv", _range(0, 5)),),
    )
    # The explicitly targeted Track is not part of the current Track list.
    session.enable_patch("asset-1", PatchComponent.VIDEO, "missing")
    tracks = (_video_track("v1"), _audio_track("a1"))
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.TARGET_NOT_FOUND)


def test_locked_target_is_structured_blocker() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),),
        common_range=_range(0, 5),
        stream_ranges=(("sv", _range(0, 5)),),
    )
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    tracks = (_video_track("v1", 0, locked=True),)
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    blocker = next(
        item
        for item in evaluation.blockers
        if item.code is TargetPatchBlockerCode.TARGET_LOCKED
    )
    assert blocker.track_id == "v1"
    assert blocker.recovery


def test_source_not_ready_is_structured_blocker() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(SourceComponent(PatchComponent.VIDEO, ("sv",), None, False),),
        common_range=_range(0, 5),
        stream_ranges=(("sv", _range(0, 5)),),
    )
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    tracks = (_video_track("v1"),)
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.SOURCE_NOT_READY)
    assert not evaluation.is_ready


def test_no_component_is_structured_blocker() -> None:
    session = TargetPatchSession()
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(),
        common_range=_range(0, 5),
    )
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    tracks = (_video_track("v1"),)
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.COMPONENT_UNAVAILABLE)


def test_stale_revision_blocks_and_reports_expected_revision() -> None:
    session = TargetPatchSession()
    availability = _av_availability()
    tracks = (_video_track("v1"), _audio_track("a1"))
    session.apply_default_patches(availability, tracks=tracks)
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=9, expected_revision=4
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.STALE_REVISION)
    assert not evaluation.is_ready


def test_explicit_source_range_overrides_common_range() -> None:
    session = TargetPatchSession()
    explicit = _range(2, 3)
    availability = _av_availability(source_range=explicit)
    tracks = (_video_track("v1", is_main=True), _audio_track("a1"))
    session.apply_default_patches(availability, tracks=tracks)
    evaluation = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert evaluation.effective_range == explicit
    assert evaluation.is_ready


# ---------------------------------------------------------------------------
# Session isolation, lifecycle, and Project immutability
# ---------------------------------------------------------------------------


def test_session_isolation_between_tabs() -> None:
    tab_a = TargetPatchSession()
    tab_b = TargetPatchSession()

    tab_a.toggle_track_target(TrackKind.MEDIA, "v1")
    tab_a.enable_patch("asset-a", PatchComponent.VIDEO, "v1")

    assert tab_b.track_target_ids(TrackKind.MEDIA) == ()
    assert tab_b.patches_for("asset-a") == ()
    assert not tab_b.targets.is_target("v1")


def test_tab_switch_preserves_session_state() -> None:
    session = TargetPatchSession()
    session.toggle_track_target(TrackKind.MEDIA, "a1")
    session.enable_patch("asset-1", PatchComponent.AUDIO, "a1")

    # Switching away and back is modeled by simply retaining the tab's session.
    assert session.track_target_ids(TrackKind.MEDIA) == ("a1",)
    assert session.patch("asset-1", PatchComponent.AUDIO).target_track_id == "a1"


def test_tab_close_clears_session_state() -> None:
    session = TargetPatchSession()
    session.toggle_track_target(TrackKind.MEDIA, "v1")
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    session.clear_all()
    assert session.targets.is_empty()
    assert session.patches_for("asset-1") == ()


def test_media_mutation_invalidates_asset_patches() -> None:
    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    session.enable_patch("asset-2", PatchComponent.VIDEO, "v1")

    removed = session.invalidate_for_asset("asset-1", reason="media_replaced")
    assert removed == 1
    assert session.patches_for("asset-1") == ()
    assert len(session.patches_for("asset-2")) == 1


def test_session_mutations_never_touch_project_revision() -> None:
    # The session has no Project reference; a Project revision passed in stays
    # exactly as observed by the caller, and the session keeps its own revision.
    session = TargetPatchSession()
    project_revision = 7
    session.toggle_track_target(TrackKind.MEDIA, "v1")
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    assert project_revision == 7
    assert session.revision >= 1


def test_value_objects_validate() -> None:
    with pytest.raises(TypeError):
        SourcePatch(asset_id="", component=PatchComponent.VIDEO, enabled=True)
    with pytest.raises(TypeError):
        SourcePatch(asset_id="a", component="video", enabled=True)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SourcePatch(asset_id="a", component=PatchComponent.VIDEO, enabled="yes")  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        SourceComponent(PatchComponent.VIDEO, ("sv1", "sv2"), "sa", True)
    with pytest.raises(TypeError):
        SourceComponent(PatchComponent.VIDEO, ("sv",), None, "ready")  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        SourceAvailability(asset_id="a", components="nope")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SourceAvailability(asset_id="a", components=(), common_range="x")  # type: ignore[arg-type]


def test_no_op_patch_set_keeps_revision() -> None:
    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    revision = session.revision
    session.enable_patch("asset-1", PatchComponent.VIDEO, "v1")
    assert session.revision == revision


def test_target_patch_public_api_is_exported_at_package_root() -> None:
    import movix.app as app_module

    expected = (
        "PatchComponent",
        "SourceAvailability",
        "SourceComponent",
        "SourcePatch",
        "TargetPatchBlocker",
        "TargetPatchBlockerCode",
        "TargetPatchEvaluation",
        "TargetPatchSession",
        "TargetTrackView",
        "TrackTargetState",
    )
    for name in expected:
        assert name in app_module.__all__
        assert getattr(app_module, name) is getattr(target_patch_module, name)


def test_stream_ranges_dynamic_evaluation_and_patch_toggle_recovery() -> None:
    session = TargetPatchSession()
    # Video: 0-10s, Audio1: 0-6s, Audio2: 0-4s, Audio3: 12-15s (disjoint)
    video_range = _range(0, 10)
    audio1_range = _range(0, 6)
    audio2_range = _range(0, 4)
    audio3_range = _range(12, 3)

    availability = SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("v_stream",), None, True),
            SourceComponent(
                PatchComponent.AUDIO, ("a_stream_1", "a_stream_2", "a_stream_3"), None, True
            ),
        ),
        common_range=video_range,
        stream_ranges=(
            ("v_stream", video_range),
            ("a_stream_1", audio1_range),
            ("a_stream_2", audio2_range),
            ("a_stream_3", audio3_range),
        ),
    )
    tracks = (_video_track("v1"), _audio_track("a1"))

    # 1. Enable both: video defaults to v_stream, audio set to a_stream_1 (0-6s)
    session.enable_patch(
        "asset-1", PatchComponent.VIDEO, target_track_id="v1", stream_id="v_stream"
    )
    session.enable_patch(
        "asset-1", PatchComponent.AUDIO, target_track_id="a1", stream_id="a_stream_1"
    )
    eval_1 = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_1.is_ready is True
    assert eval_1.effective_range == audio1_range
    assert eval_1.blockers == ()

    # 2. Switch audio to a_stream_2 (shorter: 0-4s)
    session.set_patch_stream("asset-1", PatchComponent.AUDIO, "a_stream_2")
    eval_2 = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_2.is_ready is True
    assert eval_2.effective_range == audio2_range
    assert eval_2.blockers == ()

    # 3. Switch audio to a_stream_3 (no overlap with video 0-10s)
    session.set_patch_stream("asset-1", PatchComponent.AUDIO, "a_stream_3")
    eval_3 = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_3.is_ready is False
    assert eval_3.effective_range is None
    assert eval_3.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)

    # 4. Explicit range [1s, 3s] is inside video but outside audio3 -> rejected!
    explicit = _range(1, 2)
    with_exp = availability.with_source_range(explicit)
    eval_4 = session.evaluate(
        with_exp, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_4.is_ready is False
    assert eval_4.effective_range is None
    assert eval_4.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)

    # 5. Disable audio patch -> video-only restores!
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    eval_5 = session.evaluate(
        with_exp, tracks=tracks, project_revision=1, expected_revision=1
    )
    # With explicit range [1s, 3s], valid for video (0-10s)
    assert eval_5.is_ready is True
    assert eval_5.effective_range == explicit
    assert not eval_5.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)

    # 6. Clear explicit range -> video-only uses its own full range [0-10s]
    eval_6 = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_6.is_ready is True
    assert eval_6.effective_range == video_range
    assert not eval_6.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)


def test_unknown_range_for_all_enabled_streams_blocks_even_with_explicit_range() -> None:
    session = TargetPatchSession()
    # Streams have no known duration/range (stream_ranges is empty)
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),
            SourceComponent(PatchComponent.AUDIO, ("sa",), None, True),
        ),
        stream_ranges=(),
    )
    tracks = (_video_track("v1"), _audio_track("a1"))
    session.enable_patch(
        "asset-1", PatchComponent.VIDEO, target_track_id="v1", stream_id="sv"
    )

    # Video-only enabled, but stream range is unknown -> blocked
    eval_no_exp = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_no_exp.is_ready is False
    assert eval_no_exp.effective_range is None
    assert eval_no_exp.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)

    # Setting explicit In/Out CANNOT clear the blocker when stream range is unprovable
    with_exp = availability.with_source_range(_range(1, 4))
    eval_with_exp = session.evaluate(
        with_exp, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_with_exp.is_ready is False
    assert eval_with_exp.effective_range is None
    assert eval_with_exp.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)


def test_unknown_range_for_partial_enabled_streams_blocks_even_with_explicit_range() -> None:
    session = TargetPatchSession()
    # Video stream sv has a known range [0, 10s], but audio stream sa range is unknown
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("sv",), None, True),
            SourceComponent(PatchComponent.AUDIO, ("sa",), None, True),
        ),
        stream_ranges=(("sv", _range(0, 10)),),
    )
    tracks = (_video_track("v1"), _audio_track("a1"))
    session.enable_patch(
        "asset-1", PatchComponent.VIDEO, target_track_id="v1", stream_id="sv"
    )
    session.enable_patch(
        "asset-1", PatchComponent.AUDIO, target_track_id="a1", stream_id="sa"
    )

    # Both enabled: Audio range is unknown -> blocked even with explicit range in video
    with_exp = availability.with_source_range(_range(2, 3))
    eval_both = session.evaluate(
        with_exp, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_both.is_ready is False
    assert eval_both.effective_range is None
    assert eval_both.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)

    # Disabling audio leaves only video (which has provable range containing [2, 5s]) -> ready!
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    eval_video_only = session.evaluate(
        with_exp, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_video_only.is_ready is True
    assert eval_video_only.effective_range == _range(2, 3)
    assert not eval_video_only.has_blocker(
        TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
    )

    # Clear Range on video-only restores the known stream's full presentation range [0, 10s)
    eval_video_cleared = session.evaluate(
        availability, tracks=tracks, project_revision=1, expected_revision=1
    )
    assert eval_video_cleared.is_ready is True
    assert eval_video_cleared.effective_range == _range(0, 10)
    assert not eval_video_cleared.has_blocker(
        TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
    )


# ---------------------------------------------------------------------------
# Q1-A ordered audio multi-selection (session-only)
# ---------------------------------------------------------------------------


def test_audio_selection_is_unset_by_default_and_viewed_stream_is_none() -> None:
    session = TargetPatchSession()

    assert session.has_explicit_audio_selection("asset-1") is False
    assert session.audio_selected_stream_ids("asset-1") == ()
    assert session.viewed_audio_stream_id("asset-1") is None

    # Setting the viewed stream to its current value is a no-op.
    initial = session.revision
    session.set_viewed_audio_stream("asset-1", None)
    assert session.revision == initial


def test_audio_selection_toggle_materialises_default_then_toggles() -> None:
    session = TargetPatchSession()

    # The first toggle extends the current default single stream.
    assert session.toggle_audio_selection(
        "asset-1", "sa", default=("sa",)
    ) == ()
    assert session.has_explicit_audio_selection("asset-1") is True

    assert session.toggle_audio_selection(
        "asset-1", "sb", default=("sa",)
    ) == ("sb",)
    assert session.toggle_audio_selection(
        "asset-1", "sa", default=("sa",)
    ) == ("sb", "sa")
    assert session.toggle_audio_selection(
        "asset-1", "sb", default=("sa",)
    ) == ("sa",)
    assert session.audio_selected_stream_ids("asset-1") == ("sa",)


def test_setting_the_same_audio_selection_is_a_no_op() -> None:
    session = TargetPatchSession()
    session.set_audio_selection("asset-1", ("sa", "sb"))
    revision = session.revision

    session.set_audio_selection("asset-1", ("sa", "sb"))

    assert session.revision == revision


def test_viewed_audio_stream_is_independent_from_the_selection() -> None:
    session = TargetPatchSession()
    session.set_audio_selection("asset-1", ("sa", "sb"))

    session.set_viewed_audio_stream("asset-1", "sb")

    assert session.viewed_audio_stream_id("asset-1") == "sb"
    # Switching the viewed stream never touches the placement selection.
    assert session.audio_selected_stream_ids("asset-1") == ("sa", "sb")

    session.set_viewed_audio_stream("asset-1", "sa")

    assert session.viewed_audio_stream_id("asset-1") == "sa"
    assert session.audio_selected_stream_ids("asset-1") == ("sa", "sb")


def test_audio_selection_is_cleared_with_the_asset_and_on_close() -> None:
    session = TargetPatchSession()
    session.set_audio_selection("asset-1", ("sa",))
    session.set_viewed_audio_stream("asset-1", "sa")

    session.clear_asset("asset-1")

    assert session.has_explicit_audio_selection("asset-1") is False
    assert session.viewed_audio_stream_id("asset-1") is None

    session.set_audio_selection("asset-2", ("sa",))
    session.set_viewed_audio_stream("asset-2", "sa")
    session.clear_all()

    assert session.has_explicit_audio_selection("asset-2") is False
    assert session.viewed_audio_stream_id("asset-2") is None


def test_audio_selection_is_isolated_between_tabs() -> None:
    first = TargetPatchSession()
    second = TargetPatchSession()

    first.set_audio_selection("asset-1", ("sa", "sb"))
    first.set_viewed_audio_stream("asset-1", "sb")

    assert second.has_explicit_audio_selection("asset-1") is False
    assert second.audio_selected_stream_ids("asset-1") == ()
    assert second.viewed_audio_stream_id("asset-1") is None
