"""Delivery purposes, presets, ranges, targets and frozen requests."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.export import observe_local_file
from movix.export.delivery import (
    BUILTIN_DELIVERY_PRESETS,
    CAPTION_DELIVERY_PRESET_ID,
    DELIVERY_PRESET_CODEC_VERSION,
    REVIEW_SHARE_PRESET_ID,
    DeliveryCaptionPolicy,
    DeliveryContainer,
    DeliveryIssueCode,
    DeliveryPreset,
    DeliveryPresetLibrary,
    DeliveryPresetStore,
    DeliveryPurpose,
    DeliveryRange,
    DeliveryRangeScope,
    DeliverySettings,
    DeliveryTargetKind,
    DeliveryTargetLayout,
    DeliveryValidationError,
    DeliveryVideoCodec,
    assert_supported_settings,
    decode_user_presets,
    delivery_target_layout_for,
    encode_user_presets,
    evaluate_burn_in_blocker,
    freeze_delivery_request,
    preview_delivery_request,
    refreeze_failed_targets,
    replace_delivery_targets,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    ProgramRangeRequest,
    evaluate_full_program,
    evaluate_program_range,
)
from tests.export.support import make_export_scenario


def _program(project, timeline_id: str) -> ProgramEvaluationSuccess:
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session-delivery-test",
            project.id,
            project.sequence.id,
            timeline_id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _range_program(
    project,
    timeline_id: str,
    start_frame: int,
    end_frame: int,
) -> ProgramEvaluationSuccess:
    rate = project.sequence.program_settings.edit_rate
    start = Time.frames(start_frame, rate)
    end = Time.frames(end_frame, rate)
    program = evaluate_program_range(
        project,
        correlation=ProgramInputCorrelation(
            "session-delivery-test",
            project.id,
            project.sequence.id,
            timeline_id,
            0,
            create_project_semantic_snapshot(project),
        ),
        request=ProgramRangeRequest(start, end - start),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _caption_project(*, cues: bool = True, main: bool = True):
    scenario = make_export_scenario(duration=Time.seconds(2))
    project = scenario.project
    track = CaptionTrack(
        CaptionLanguage("zh-Hans"),
        CaptionStyle.default(font_family="Microsoft YaHei"),
        (
            (
                CaptionCue(
                    "cue-1",
                    "first",
                    TimeRange(
                        Time.frames(10, project.sequence.program_settings.edit_rate),
                        Time.frames(20, project.sequence.program_settings.edit_rate),
                    ),
                ),
                CaptionCue(
                    "cue-2",
                    "second",
                    TimeRange(
                        Time.frames(30, project.sequence.program_settings.edit_rate),
                        Time.frames(15, project.sequence.program_settings.edit_rate),
                    ),
                ),
            )
            if cues
            else ()
        ),
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="captions",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=track,
    )
    if main:
        project.edit_timeline(project.timeline.id).set_main_caption_track(
            "captions"
        )
    return scenario.project, scenario.timeline_id


def _freeze(
    scenario,
    tmp_path: Path,
    *,
    settings: DeliverySettings | None = None,
    preset: DeliveryPreset | None = None,
    requested_range: DeliveryRange | None = None,
    base_name: str = "delivery",
    video_observation=None,
    sidecar_observation=None,
):
    settings = DeliverySettings() if settings is None else settings
    preset = (
        BUILTIN_DELIVERY_PRESETS[0] if preset is None else preset
    )
    requested_range = (
        DeliveryRange() if requested_range is None else requested_range
    )
    layout = DeliveryTargetLayout(str(tmp_path), base_name)
    program = (
        _range_program(
            scenario.project,
            scenario.timeline_id,
            requested_range.start_frame,
            requested_range.end_frame,
        )
        if requested_range.scope is DeliveryRangeScope.EXPLICIT
        else _program(scenario.project, scenario.timeline_id)
    )
    return freeze_delivery_request(
        project=scenario.project,
        program=program,
        settings=settings,
        preset=preset,
        requested_range=requested_range,
        layout=layout,
        video_target_observation=(
            observe_local_file(layout.video_path)
            if video_observation is None
            else video_observation
        ),
        sidecar_target_observation=(
            observe_local_file(layout.sidecar_path)
            if sidecar_observation is None
            and settings.delivers_sidecar
            else sidecar_observation
        ),
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project_revision=3,
        project_name="Export",
        project_dirty=True,
        project_path=None,
    )


def test_builtin_presets_cover_the_three_authorized_purposes() -> None:
    purposes = {preset.purpose for preset in BUILTIN_DELIVERY_PRESETS}
    assert purposes == set(DeliveryPurpose)
    assert len({preset.preset_id for preset in BUILTIN_DELIVERY_PRESETS}) == 3
    assert all(preset.builtin for preset in BUILTIN_DELIVERY_PRESETS)
    caption = next(
        preset
        for preset in BUILTIN_DELIVERY_PRESETS
        if preset.preset_id == CAPTION_DELIVERY_PRESET_ID
    )
    assert caption.settings.captions is DeliveryCaptionPolicy.SIDECAR


def test_preset_lifecycle_copies_edits_and_restores_without_rewriting_builtin(
) -> None:
    library = DeliveryPresetLibrary()
    builtin = library.get(REVIEW_SHARE_PRESET_ID)
    copy = library.copy_builtin(builtin.preset_id)
    assert copy.builtin is False
    assert copy.settings == builtin.settings
    assert copy.preset_id != builtin.preset_id
    saved = library.save_user(replace(copy, name="My review"))
    assert saved.preset_id == copy.preset_id
    assert library.get(copy.preset_id).name == "My review"
    assert library.get(builtin.preset_id).name == builtin.name

    second = library.copy_builtin(REVIEW_SHARE_PRESET_ID)
    with pytest.raises(DeliveryValidationError) as conflict:
        library.save_user(replace(second, name="my review "))
    assert conflict.value.code is DeliveryIssueCode.PRESET_NAME_CONFLICT

    with pytest.raises(ValueError):
        replace(copy, preset_id=builtin.preset_id)

    with pytest.raises(DeliveryValidationError) as builtin_edit:
        library.save_user(builtin)
    assert builtin_edit.value.code is DeliveryIssueCode.PRESET_BUILTIN_READONLY

    deleted = library.delete_user(copy.preset_id)
    assert deleted.preset_id == copy.preset_id
    assert library.user_presets == ()
    assert library.get(REVIEW_SHARE_PRESET_ID).settings == DeliverySettings()

    with pytest.raises(DeliveryValidationError) as builtin_delete:
        library.delete_user(REVIEW_SHARE_PRESET_ID)
    assert builtin_delete.value.code is DeliveryIssueCode.PRESET_BUILTIN_READONLY


def test_user_preset_document_round_trip_is_strict() -> None:
    library = DeliveryPresetLibrary()
    preset = library.save_user(
        replace(library.copy_builtin(REVIEW_SHARE_PRESET_ID), name="Mine")
    )
    text = encode_user_presets((preset,))
    payload = json.loads(text)
    assert payload["version"] == DELIVERY_PRESET_CODEC_VERSION
    restored = decode_user_presets(text)
    assert len(restored) == 1
    assert restored[0].preset_id == preset.preset_id
    assert restored[0].name == preset.name
    assert restored[0].purpose is preset.purpose
    assert restored[0].settings == preset.settings
    assert restored[0].builtin is False

    payload["presets"][0]["builtin"] = False
    with pytest.raises(ValueError):
        decode_user_presets(json.dumps(payload))

    payload = json.loads(text)
    payload["presets"][0]["settings"]["container"] = "mkv"
    with pytest.raises(ValueError):
        decode_user_presets(json.dumps(payload))

    payload = json.loads(text)
    payload["presets"][0]["purpose"] = "upload_to_platform"
    with pytest.raises(ValueError):
        decode_user_presets(json.dumps(payload))


def test_preset_store_persists_only_user_presets(tmp_path: Path) -> None:
    library = DeliveryPresetLibrary()
    preset = library.save_user(
        replace(library.copy_builtin(REVIEW_SHARE_PRESET_ID), name="Mine")
    )
    store = DeliveryPresetStore(tmp_path / "delivery_presets.json")
    store.save((preset,))
    loaded = DeliveryPresetStore(store.path).load()
    assert len(loaded) == 1
    assert loaded[0].settings == preset.settings
    assert loaded[0].name == preset.name
    assert DeliveryPresetStore(None).load() == ()
    DeliveryPresetStore(None).save((preset,))


def test_unreadable_user_preset_document_keeps_builtins_and_user_bytes(
    tmp_path: Path,
) -> None:
    """A bounded user document can never block the product from starting."""

    library = DeliveryPresetLibrary()
    preset = library.save_user(
        replace(library.copy_builtin(REVIEW_SHARE_PRESET_ID), name="Mine")
    )
    valid = encode_user_presets((preset,))
    unknown_version = json.dumps(
        {
            "version": "movix.delivery_presets.v9",
            "presets": json.loads(valid)["presets"],
        }
    )
    unsupported = json.loads(valid)
    unsupported["presets"][0]["settings"]["container"] = "mkv"
    for index, text in enumerate(
        (
            "{not json",
            "",
            unknown_version,
            json.dumps(unsupported),
            json.dumps({"version": DELIVERY_PRESET_CODEC_VERSION}),
        )
    ):
        path = tmp_path / f"delivery_presets_{index}.json"
        path.write_text(text, encoding="utf-8")
        store = DeliveryPresetStore(path)
        assert store.load() == ()
        assert store.unreadable_reason == (
            DeliveryIssueCode.PRESET_DOCUMENT_UNREADABLE.value
        )
        # Rejecting the document never rewrites or deletes the user's bytes.
        assert path.read_text(encoding="utf-8") == text
        assert DeliveryPresetLibrary(store.load()).builtins

    # An explicit save replaces the rejected document atomically.
    path = tmp_path / "delivery_presets_0.json"
    store = DeliveryPresetStore(path)
    assert store.load() == ()
    store.save((preset,))
    assert store.unreadable_reason is None
    reloaded = DeliveryPresetStore(path)
    assert [item.name for item in reloaded.load()] == ["Mine"]
    assert reloaded.unreadable_reason is None
    assert all(not item.name.endswith(".tmp") for item in tmp_path.iterdir())


def test_unsupported_settings_are_rejected_before_start() -> None:
    with pytest.raises(TypeError):
        DeliverySettings(container="mp4")  # type: ignore[arg-type]
    bogus = DeliverySettings()
    object.__setattr__(bogus, "container", "mkv")
    with pytest.raises(DeliveryValidationError) as unsupported:
        assert_supported_settings(bogus)
    assert unsupported.value.code is DeliveryIssueCode.SETTINGS_UNSUPPORTED
    assert DeliveryContainer.MP4.value == "mp4"
    assert DeliveryVideoCodec.H264.value == "h264"
    assert DeliverySettings().captions is DeliveryCaptionPolicy.NONE


def test_delivery_range_resolves_full_and_explicit_frames() -> None:
    edit_rate = FrameRate(25)
    end = Time.frames(50, edit_rate)
    full = DeliveryRange()
    assert full.resolve(edit_rate, end) == TimeRange.from_start_end(
        Time.zero(), end
    )
    explicit = DeliveryRange(DeliveryRangeScope.EXPLICIT, 10, 40)
    assert explicit.resolve(edit_rate, end) == TimeRange.from_start_end(
        Time.frames(10, edit_rate), Time.frames(40, edit_rate)
    )

    with pytest.raises(DeliveryValidationError) as empty:
        DeliveryRange(DeliveryRangeScope.EXPLICIT, 10, 10).resolve(
            edit_rate, end
        )
    assert empty.value.code is DeliveryIssueCode.RANGE_EMPTY

    with pytest.raises(DeliveryValidationError) as reversed_range:
        DeliveryRange(DeliveryRangeScope.EXPLICIT, 20, 10).resolve(
            edit_rate, end
        )
    assert reversed_range.value.code is DeliveryIssueCode.RANGE_REVERSED

    with pytest.raises(DeliveryValidationError) as out_of_bounds:
        DeliveryRange(DeliveryRangeScope.EXPLICIT, 10, 60).resolve(
            edit_rate, end
        )
    assert out_of_bounds.value.code is DeliveryIssueCode.RANGE_OUT_OF_BOUNDS

    with pytest.raises(DeliveryValidationError) as no_content:
        DeliveryRange().resolve(edit_rate, Time.zero())
    assert no_content.value.code is DeliveryIssueCode.RANGE_EMPTY


def test_target_layout_rejects_illegal_names_and_paths() -> None:
    with pytest.raises(DeliveryValidationError):
        DeliveryTargetLayout("relative/dir", "name")
    with pytest.raises(DeliveryValidationError):
        DeliveryTargetLayout(str(Path.cwd()), "../escape")
    with pytest.raises(DeliveryValidationError):
        DeliveryTargetLayout(str(Path.cwd()), "in/valid")
    with pytest.raises(DeliveryValidationError):
        DeliveryTargetLayout(str(Path.cwd()), "trailing ")
    layout = DeliveryTargetLayout(str(Path.cwd()), "cut")
    assert layout.video_path.endswith("cut.mp4")
    assert layout.sidecar_path.endswith("cut.srt")
    assert layout.target_paths(DeliverySettings()) == (layout.video_path,)
    assert layout.target_paths(
        DeliverySettings(captions=DeliveryCaptionPolicy.SIDECAR)
    ) == (layout.video_path, layout.sidecar_path)


def test_freezing_a_full_sequence_request_records_frozen_facts(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    request = _freeze(scenario, tmp_path)
    assert request.requested_range == TimeRange.from_start_end(
        Time.zero(), Time.seconds(2)
    )
    assert request.plan.timeline_duration == Time.seconds(2)
    assert request.plan.program_start == Time.zero()
    assert request.plan.video_frame_count == 50
    assert request.is_range_delivery is False
    assert request.project_dirty is True
    assert request.project_revision == 3
    assert request.settings == DeliverySettings()
    assert request.caption_cues == ()
    assert request.expected_target_paths == (request.video_target_path,)
    assert {item.kind.value for item in request.media_requirements} == {
        "video",
        "audio",
    }
    assert delivery_target_layout_for(request).base_name == "delivery"


def test_freezing_an_explicit_range_shifts_output_and_keeps_program_start(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    request = _freeze(
        scenario,
        tmp_path,
        requested_range=DeliveryRange(DeliveryRangeScope.EXPLICIT, 10, 40),
    )
    assert request.plan.timeline_duration == Time.frames(
        30, scenario.project.sequence.program_settings.edit_rate
    )
    assert request.plan.program_start == Time.frames(
        10, scenario.project.sequence.program_settings.edit_rate
    )
    assert request.plan.video_frame_count == 30
    assert request.plan.segments[0].timeline_range.start == Time.zero()
    assert request.is_range_delivery is True


def test_freezing_a_sidecar_delivery_clips_and_shifts_caption_cues(
    tmp_path: Path,
) -> None:
    project, timeline_id = _caption_project()
    scenario = make_export_scenario(duration=Time.seconds(2))
    del scenario
    from tests.export.support import ExportScenario

    scenario = ExportScenario(
        project=project,
        timeline_id=timeline_id,
        video_track_id="v1",
        audio_track_id="v1",
    )
    preset = next(
        item for item in BUILTIN_DELIVERY_PRESETS
        if item.preset_id == CAPTION_DELIVERY_PRESET_ID
    )
    request = _freeze(
        scenario,
        tmp_path,
        settings=preset.settings,
        preset=preset,
        requested_range=DeliveryRange(DeliveryRangeScope.EXPLICIT, 15, 40),
    )
    assert request.settings.delivers_sidecar is True
    assert request.sidecar_target_path is not None
    assert request.caption_track_id == "captions"
    assert request.caption_language is not None
    assert request.caption_language.tag == "zh-Hans"
    assert [
        (cue.timeline_range.start, cue.timeline_range.end)
        for cue in request.caption_cues
    ] == [
        (Time.zero(), Time.frames(15, project.sequence.program_settings.edit_rate)),
        (
            Time.frames(15, project.sequence.program_settings.edit_rate),
            Time.frames(25, project.sequence.program_settings.edit_rate),
        ),
    ]
    assert request.expected_target_paths == (
        request.video_target_path,
        request.sidecar_target_path,
    )


def test_sidecar_delivery_requires_a_main_track_with_cues(
    tmp_path: Path,
) -> None:
    preset = next(
        item for item in BUILTIN_DELIVERY_PRESETS
        if item.preset_id == CAPTION_DELIVERY_PRESET_ID
    )
    project, timeline_id = _caption_project(main=False)
    from tests.export.support import ExportScenario

    scenario = ExportScenario(project, timeline_id, "v1", "v1")
    with pytest.raises(DeliveryValidationError) as missing:
        _freeze(
            scenario, tmp_path, settings=preset.settings, preset=preset
        )
    assert missing.value.code is DeliveryIssueCode.CAPTION_TRACK_REQUIRED

    project, timeline_id = _caption_project(cues=False)
    scenario = ExportScenario(project, timeline_id, "v1", "v1")
    with pytest.raises(DeliveryValidationError) as empty:
        _freeze(
            scenario, tmp_path, settings=preset.settings, preset=preset
        )
    assert empty.value.code is DeliveryIssueCode.CAPTION_TRACK_EMPTY


def test_range_without_sidecar_cues_is_rejected(tmp_path: Path) -> None:
    preset = next(
        item for item in BUILTIN_DELIVERY_PRESETS
        if item.preset_id == CAPTION_DELIVERY_PRESET_ID
    )
    project, timeline_id = _caption_project()
    from tests.export.support import ExportScenario

    scenario = ExportScenario(project, timeline_id, "v1", "v1")
    with pytest.raises(DeliveryValidationError) as no_cues:
        _freeze(
            scenario,
            tmp_path,
            settings=preset.settings,
            preset=preset,
            requested_range=DeliveryRange(DeliveryRangeScope.EXPLICIT, 45, 50),
        )
    assert no_cues.value.code is DeliveryIssueCode.CAPTION_RANGE_EMPTY


def test_target_observations_must_describe_the_frozen_paths(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    other = tmp_path / "other.mp4"
    other_observation = observe_local_file(other)
    with pytest.raises(DeliveryValidationError) as mismatch:
        _freeze(
            scenario,
            tmp_path,
            video_observation=other_observation,
        )
    assert mismatch.value.code is DeliveryIssueCode.TARGET_STALE

    video_path = DeliveryTargetLayout(str(tmp_path), "delivery").video_path
    video_path_obj = Path(video_path)
    video_path_obj.write_bytes(b"existing")
    observation = observe_local_file(video_path)
    video_path_obj.write_bytes(b"changed-externally")
    with pytest.raises(DeliveryValidationError) as stale:
        _freeze(
            scenario,
            tmp_path,
            video_observation=observation,
        )
    assert stale.value.code is DeliveryIssueCode.TARGET_STALE


def test_frozen_request_rejects_a_plan_for_another_range(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    request = _freeze(scenario, tmp_path)
    with pytest.raises(ValueError):
        replace(
            request,
            requested_range=TimeRange.from_start_end(
                Time.zero(), Time.seconds(1)
            ),
        )


def test_replacing_frozen_targets_keeps_program_and_settings(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    request = _freeze(scenario, tmp_path)
    layout = DeliveryTargetLayout(str(tmp_path / "new"), "second")
    Path(layout.canonical_directory()).mkdir(parents=True, exist_ok=True)
    retargeted = replace_delivery_targets(
        request,
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
    )
    assert retargeted.request_id != request.request_id
    assert retargeted.program is request.program
    assert retargeted.plan is request.plan
    assert retargeted.requested_range == request.requested_range
    assert retargeted.settings == request.settings
    assert retargeted.video_target_path == layout.video_path

def _control_caption_font(monkeypatch, *, available: bool):
    from movix.media import caption_rendering

    state = {"available": available}

    def observe(font):
        return caption_rendering.CaptionFontObservation(
            family=font.family,
            weight=font.weight,
            italic=font.italic,
            available=state["available"],
            resolved_family=font.family if state["available"] else None,
            matched_weight=font.weight if state["available"] else 0,
            matched_italic=font.italic if state["available"] else False,
        )

    def missing(font, texts):
        del font, texts
        return ()

    monkeypatch.setattr(
        caption_rendering,
        "observe_caption_font",
        observe,
    )
    monkeypatch.setattr(
        caption_rendering,
        "caption_missing_glyphs",
        missing,
    )
    return state


def test_burn_in_readiness_is_observed_at_launch_not_frozen(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A font that became available again can redeliver the frozen video."""

    project, timeline_id = _caption_project()
    state = _control_caption_font(monkeypatch, available=False)
    settings = DeliverySettings(
        captions=DeliveryCaptionPolicy.BURN_IN_AND_SIDECAR,
    )
    preset = DeliveryPreset(
        preset_id="user.delivery.burn_in_test",
        name="Burn-in test",
        purpose=DeliveryPurpose.CAPTION_DELIVERY,
        settings=settings,
        builtin=False,
    )
    layout = DeliveryTargetLayout(str(tmp_path), "burn-in")
    program = _program(project, timeline_id)
    preview = preview_delivery_request(
        project=project,
        program=program,
        settings=settings,
        preset=preset,
        requested_range=DeliveryRange(),
        layout=layout,
    )
    assert preview.burn_in_blocked_code == "export_caption_font_unavailable"
    assert (
        evaluate_burn_in_blocker(project, settings)
        == "export_caption_font_unavailable"
    )
    request = freeze_delivery_request(
        project=project,
        program=program,
        settings=settings,
        preset=preset,
        requested_range=DeliveryRange(),
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
        sidecar_target_observation=observe_local_file(layout.sidecar_path),
        tab_id="tab",
        session_id="session",
        runtime_id="runtime",
        runtime_generation=0,
        project_revision=0,
        project_name=project.name,
        project_dirty=False,
        project_path=None,
    )
    # Freezing a request that also delivers an SRT is allowed, and the
    # environmental observation is not part of the frozen request.
    assert not hasattr(request, "burn_in_blocked_code")
    assert request.target_kinds == (
        DeliveryTargetKind.VIDEO,
        DeliveryTargetKind.CAPTION_SIDECAR,
    )
    frozen_facts = (
        request.program,
        request.plan,
        request.settings,
        request.requested_range,
        request.caption_track_id,
        request.caption_language,
        request.caption_cues,
        request.video_target_path,
        request.sidecar_target_path,
    )

    # Only the environment observation changes; the Project is untouched.
    state["available"] = True
    assert evaluate_burn_in_blocker(project, settings) is None
    recovered = refreeze_failed_targets(
        request,
        kinds=(DeliveryTargetKind.VIDEO,),
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
    )
    assert recovered.request_id != request.request_id
    assert recovered.target_kinds == (DeliveryTargetKind.VIDEO,)
    assert recovered.expected_target_paths == (request.video_target_path,)
    assert (
        recovered.program,
        recovered.plan,
        recovered.settings,
        recovered.requested_range,
        recovered.caption_track_id,
        recovered.caption_language,
        recovered.caption_cues,
        recovered.video_target_path,
    ) == frozen_facts[:-1]
    # The published SRT is not part of the recovery request.
    assert recovered.sidecar_target_path is None
    assert evaluate_burn_in_blocker(recovered.project, recovered.settings) is None

    # Still-missing observation keeps the target-level code.
    state["available"] = False
    assert (
        evaluate_burn_in_blocker(recovered.project, recovered.settings)
        == "export_caption_font_unavailable"
    )
