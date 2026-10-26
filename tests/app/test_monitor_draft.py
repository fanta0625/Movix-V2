"""One session-only monitor draft owner, applied to the Program demand.

Owner: ``movix.app``. These tests resolve real Program windows from the
existing media/graphics fixtures and assert what the Program demand carries
once a monitor draft is published: the drafted value of exactly the identity
the draft names, and nothing else. They also pin the closed value set and the
coordinator lifecycle (equal draft = no refresh, wrong type = rejected).

Pixels and PCM produced from these demands are covered by the real Workspace
and shared-DSP tests; this module only owns the demand mapping.
"""

from __future__ import annotations

from fractions import Fraction
import dataclasses
import os
from pathlib import Path

import pytest

from movix.app import (
    AVPlaybackTuning,
    AVPreviewCoordinator,
    FakeAudioDevice,
    FakePlaybackClock,
    FakeVideoDecoder,
    MonitorAudioLevelDraft,
    MonitorClipTransformDraft,
    MonitorEffectDraft,
    MonitorGraphicsDraft,
    MonitorVideoParameterDraft,
    MonitorVideoTransformSetDraft,
)
from movix.app._program_preview import _ProgramPreviewProjection
from movix.app._program_preview import compile_full_program_window
from movix.core import (
    BlurEffectParams,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    EffectMask,
    FrameRate,
    SharpenEffectParams,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    create_project_semantic_snapshot,
)
from movix.core._project_codec import project_from_bytes
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)

_MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _load_project(name: str):
    path = _MEDIA_ROOT / name
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor, str(path.resolve()).replace(os.sep, "/")
    )
    return project_from_bytes(path.read_bytes(), source_context=context)


def _program(project: object) -> ProgramEvaluationSuccess:
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "monitor-draft",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _projection(
    program: ProgramEvaluationSuccess,
    draft: object | None = None,
) -> _ProgramPreviewProjection:
    # Preview demands need the admitted media observation revision of every
    # source; the value itself is a resource fact, not monitor state.
    revisions = {
        dependency.source.asset_id: 1
        for dependency in program.source_dependencies
    }
    return _ProgramPreviewProjection(
        program,
        compile_full_program_window(program, source_revisions=revisions),
        monitor_draft=draft,
    )


# ``preview_project.movix.json``: track-v2/clip-overlay covers [1/5, 38/25)
# over track-v1/clip-base-b, so one Program time shows two real layers.
_OVERLAY_TIME = Time.frames(12, FrameRate(25, 1))
_OVERLAY_CLIP = "clip-overlay"


def _overlay_layer(projection: _ProgramPreviewProjection) -> object:
    request = projection.resolve_video_request(_OVERLAY_TIME, generation=1)
    assert request is not None
    return next(
        layer for layer in request.layers if layer.clip_id == _OVERLAY_CLIP
    )


def test_video_draft_replaces_only_its_own_clip_parameters() -> None:
    program = _program(_load_project("preview_project.movix.json"))
    accepted = _overlay_layer(_projection(program))
    assert accepted.opacity == Fraction(1)
    assert accepted.transform == ClipTransform()

    draft = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        transform=ClipTransform(scale=Fraction(2)),
        opacity=Fraction(1, 3),
    )
    drafted = _overlay_layer(_projection(program, draft))
    assert drafted.opacity == Fraction(1, 3)
    assert drafted.transform.scale == Fraction(2)

    # Every other layer of the same Program time keeps its accepted values.
    request = _projection(program, draft).resolve_video_request(
        _OVERLAY_TIME, generation=1
    )
    assert request is not None
    others = [layer for layer in request.layers if layer.clip_id != _OVERLAY_CLIP]
    assert others
    assert all(layer.opacity == Fraction(1) for layer in others)
    assert all(layer.transform == ClipTransform() for layer in others)

    # A draft bound to another Clip never re-targets the overlay.
    stale = MonitorVideoParameterDraft("clip-base-b", opacity=Fraction(1, 2))
    assert _overlay_layer(_projection(program, stale)).opacity == Fraction(1)


def test_transform_set_draft_applies_each_member_to_its_own_layer() -> None:
    program = _program(_load_project("preview_project.movix.json"))
    accepted = _projection(program).resolve_video_request(
        _OVERLAY_TIME, generation=1
    )
    assert accepted is not None
    accepted_ids = {layer.clip_id for layer in accepted.layers}
    assert _OVERLAY_CLIP in accepted_ids

    dragged = ClipTransform(
        position_x=Fraction(37), scale=Fraction(3, 2)
    )
    settled = ClipTransform(position_y=Fraction(-12))
    draft = MonitorVideoTransformSetDraft(
        (
            MonitorClipTransformDraft(_OVERLAY_CLIP, dragged),
            MonitorClipTransformDraft("clip-base-a", settled),
        )
    )
    request = _projection(program, draft).resolve_video_request(
        _OVERLAY_TIME, generation=1
    )
    assert request is not None
    by_id = {layer.clip_id: layer for layer in request.layers}
    assert by_id[_OVERLAY_CLIP].transform == dragged
    assert by_id["clip-base-a"].transform == settled
    # The layer and its own window sample never disagree about the draft.
    for layer in request.layers:
        assert layer.window_sample.video.transform == layer.transform

    # A set that names only one member keeps the accepted value everywhere else.
    partial = MonitorVideoTransformSetDraft(
        (MonitorClipTransformDraft(_OVERLAY_CLIP, dragged),)
    )
    partial_request = _projection(program, partial).resolve_video_request(
        _OVERLAY_TIME, generation=1
    )
    assert partial_request is not None
    for layer in partial_request.layers:
        if layer.clip_id == _OVERLAY_CLIP:
            continue
        assert layer.transform == ClipTransform()

    # Construction rejects an empty set and a repeated member.
    with pytest.raises(ValueError):
        MonitorVideoTransformSetDraft(())
    with pytest.raises(ValueError):
        MonitorVideoTransformSetDraft(
            (
                MonitorClipTransformDraft(_OVERLAY_CLIP, dragged),
                MonitorClipTransformDraft(_OVERLAY_CLIP, settled),
            )
        )
    with pytest.raises(TypeError):
        MonitorClipTransformDraft(_OVERLAY_CLIP, "identity")


def _crop_params(left=Fraction(0), **rest):
    return CropEffectParams(
        left=left,
        top=rest.get("top", Fraction(0)),
        right=rest.get("right", Fraction(0)),
        bottom=rest.get("bottom", Fraction(0)),
    )


def _rational(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _time_document(value: Fraction) -> dict[str, int]:
    """Encode one exact second value as a Project Time document."""

    return {"value": value.numerator, "timescale": value.denominator}


def _effect_document(
    effect_id: str,
    kind: str,
    params: dict[str, object],
    *,
    enabled: bool = True,
    mask: dict[str, object] | None = None,
    active_range: tuple[Fraction, Fraction] | None = None,
) -> dict[str, object]:
    document: dict[str, object] = {
        "id": effect_id,
        "kind": kind,
        "params": params,
        "enabled": enabled,
    }
    if mask is not None:
        document["mask"] = mask
    if active_range is not None:
        start, duration = active_range
        document["active_range"] = {
            "start": _time_document(start),
            "duration": _time_document(duration),
        }
    return document


def _crop_document(left: Fraction = Fraction(0)) -> dict[str, object]:
    return _effect_document(
        "effect-crop",
        "crop",
        {
            name: _rational(left if name == "left" else Fraction(0))
            for name in ("left", "top", "right", "bottom")
        },
    )


def _blur_document(
    *,
    effect_id: str = "effect-blur",
    radius: Fraction = Fraction(4),
    enabled: bool = True,
    mask: dict[str, object] | None = None,
    active_range: tuple[Fraction, Fraction] | None = None,
) -> dict[str, object]:
    return _effect_document(
        effect_id,
        "blur",
        {"radius": _rational(radius)},
        enabled=enabled,
        mask=mask,
        active_range=active_range,
    )


def _sharpen_document(
    *,
    amount: Fraction = Fraction(1, 2),
    active_range: tuple[Fraction, Fraction] | None = None,
) -> dict[str, object]:
    return _effect_document(
        "effect-sharpen",
        "sharpen",
        {"amount": _rational(amount)},
        active_range=active_range,
    )


def _mask_document(center_x: Fraction = Fraction(1, 2)) -> dict[str, object]:
    return {
        "shape": "rectangle",
        "center_x": _rational(center_x),
        "center_y": _rational(Fraction(1, 2)),
        "width": _rational(Fraction(1)),
        "height": _rational(Fraction(1)),
        "feather": _rational(Fraction(0)),
        "invert": False,
    }


def test_effect_draft_replaces_only_params_and_mask(tmp_path: Path) -> None:
    project = _project_with_effects(
        tmp_path,
        [
            _crop_document(),
            _blur_document(mask=_mask_document()),
        ],
    )
    program = _program(project)
    accepted = _overlay_layer(_projection(program))
    assert [effect.id for effect in accepted.effects] == [
        "effect-crop",
        "effect-blur",
    ]
    accepted_crop, accepted_blur = accepted.effects
    assert accepted_blur.mask is not None

    # One parameter gesture drafts parameters only; the accepted mask is kept.
    params_only = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        effects=(
            MonitorEffectDraft(
                effect_id="effect-blur",
                kind=ClipEffectKind.BLUR,
                params=BlurEffectParams(Fraction(11)),
                mask=accepted_blur.mask,
            ),
        ),
    )
    drafted = _overlay_layer(_projection(program, params_only))
    assert [effect.id for effect in drafted.effects] == [
        "effect-crop",
        "effect-blur",
    ]
    assert drafted.effects[0] == accepted_crop
    assert drafted.effects[1].params.radius == Fraction(11)
    assert drafted.effects[1].mask == accepted_blur.mask
    assert drafted.effects[1].enabled is True
    assert drafted.effects[1].active_range is None

    # A mask gesture drafts the static mask only; the accepted params are kept.
    mask_only = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        effects=(
            MonitorEffectDraft(
                effect_id="effect-blur",
                kind=ClipEffectKind.BLUR,
                params=accepted_blur.params,
                mask=None,
            ),
        ),
    )
    unmasked = _overlay_layer(_projection(program, mask_only))
    assert unmasked.effects[1].params == accepted_blur.params
    assert unmasked.effects[1].mask is None
    # The drafted mask can also be another mask than the accepted one.
    retargeted = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        effects=(
            MonitorEffectDraft(
                effect_id="effect-blur",
                kind=ClipEffectKind.BLUR,
                params=accepted_blur.params,
                mask=EffectMask(center_x=Fraction(1, 4)),
            ),
        ),
    )
    assert _overlay_layer(_projection(program, retargeted)).effects[1].mask == (
        EffectMask(center_x=Fraction(1, 4))
    )

    # A draft for another Clip leaves the accepted stack alone.
    other = MonitorVideoParameterDraft(
        "clip-base-b",
        effects=(
            MonitorEffectDraft(
                effect_id="effect-crop",
                kind=ClipEffectKind.CROP,
                params=_crop_params(Fraction(1, 4)),
            ),
        ),
    )
    assert _overlay_layer(_projection(program, other)).effects == accepted.effects


def test_effect_draft_cannot_change_kind_enabled_range_or_order(
    tmp_path: Path,
) -> None:
    import dataclasses as _dataclasses

    # The draft value can only express the two editable fields of an existing
    # entry: identity, kind, enablement, active range and order come from the
    # accepted stack and therefore cannot be drafted at all.
    assert {field.name for field in _dataclasses.fields(MonitorEffectDraft)} == {
        "effect_id",
        "kind",
        "params",
        "mask",
    }

    project = _project_with_effects(
        tmp_path,
        [
            _crop_document(),
            # Disabled: the accepted demand must not contain it, with or
            # without a draft.
            _blur_document(effect_id="effect-blur", enabled=False),
            # Active over the sampled Clip-local window.
            _sharpen_document(active_range=(Fraction(0), Fraction(1))),
            # Declared but not active at the sampled time.
            _blur_document(
                effect_id="effect-blur-idle",
                active_range=(Fraction(3, 5), Fraction(1, 5)),
            ),
        ],
    )
    program = _program(project)
    accepted = _overlay_layer(_projection(program))
    assert [effect.id for effect in accepted.effects] == [
        "effect-crop",
        "effect-sharpen",
    ]
    active_range = accepted.effects[1].active_range
    assert active_range is not None

    # A draft for the disabled or inactive entry cannot enable/activate it.
    inactive = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        effects=(
            MonitorEffectDraft(
                effect_id="effect-blur",
                kind=ClipEffectKind.BLUR,
                params=BlurEffectParams(Fraction(30)),
            ),
            MonitorEffectDraft(
                effect_id="effect-blur-idle",
                kind=ClipEffectKind.BLUR,
                params=BlurEffectParams(Fraction(30)),
            ),
        ),
    )
    assert [
        effect.id
        for effect in _overlay_layer(_projection(program, inactive)).effects
    ] == ["effect-crop", "effect-sharpen"]

    # The same effect identity with another kind is ignored, never re-kind-ed.
    re_kinded = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        effects=(
            MonitorEffectDraft(
                effect_id="effect-crop",
                kind=ClipEffectKind.BLUR,
                params=BlurEffectParams(Fraction(30)),
            ),
        ),
    )
    re_kind_effect = _overlay_layer(_projection(program, re_kinded)).effects[0]
    assert re_kind_effect == accepted.effects[0]
    assert re_kind_effect.kind is ClipEffectKind.CROP

    # A legal draft of the active entry keeps its kind, enablement, active range
    # and stack order.
    drafted = _overlay_layer(
        _projection(
            program,
            MonitorVideoParameterDraft(
                _OVERLAY_CLIP,
                effects=(
                    MonitorEffectDraft(
                        effect_id="effect-sharpen",
                        kind=ClipEffectKind.SHARPEN,
                        params=SharpenEffectParams(Fraction(1, 4)),
                    ),
                ),
            ),
        )
    )
    assert [effect.id for effect in drafted.effects] == [
        "effect-crop",
        "effect-sharpen",
    ]
    assert drafted.effects[1].params.amount == Fraction(1, 4)
    assert drafted.effects[1].kind is ClipEffectKind.SHARPEN
    assert drafted.effects[1].enabled is True
    assert drafted.effects[1].active_range == active_range

    # An unknown identity cannot add an entry.
    unknown = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        effects=(
            MonitorEffectDraft(
                effect_id="effect-foreign",
                kind=ClipEffectKind.CROP,
                params=_crop_params(Fraction(1, 4)),
            ),
        ),
    )
    assert _overlay_layer(_projection(program, unknown)).effects == accepted.effects


def test_illegal_effect_draft_values_are_rejected_at_construction() -> None:
    with pytest.raises(TypeError):
        MonitorEffectDraft(
            effect_id="effect-crop",
            kind=ClipEffectKind.CROP,
            params=BlurEffectParams(Fraction(1)),
        )
    with pytest.raises(TypeError):
        MonitorEffectDraft(
            effect_id="effect-blur",
            kind=ClipEffectKind.BLUR,
            params=_crop_params(),
        )
    with pytest.raises(ValueError):
        MonitorEffectDraft(
            effect_id="effect-crop",
            kind=ClipEffectKind.CROP,
            params=_crop_params(),
            mask=EffectMask(),
        )
    with pytest.raises(ValueError):
        MonitorEffectDraft(
            effect_id="",
            kind=ClipEffectKind.BLUR,
            params=BlurEffectParams(Fraction(1)),
        )
    with pytest.raises(TypeError):
        MonitorEffectDraft(
            effect_id="effect-blur",
            kind="blur",  # type: ignore[arg-type]
            params=BlurEffectParams(Fraction(1)),
        )
    with pytest.raises(TypeError):
        MonitorVideoParameterDraft(
            _OVERLAY_CLIP,
            effects=(BlurEffectParams(Fraction(1)),),  # type: ignore[arg-type]
        )


def _load_project_from(path: Path):
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor, str(path.resolve()).replace(os.sep, "/")
    )
    return project_from_bytes(path.read_bytes(), source_context=context)


def _project_with_effects(tmp_path: Path, effects: list[dict[str, object]]):
    """Return the preview fixture plus the given accepted effect stack.

    The effect documents are injected into the fixture bytes so this test reads
    a real Project through the production reader instead of relying on an
    in-memory shortcut.
    """

    import json

    document = json.loads(
        (_MEDIA_ROOT / "preview_project.movix.json").read_text(
            encoding="utf-8"
        )
    )
    overlay_track = next(
        track
        for track in document["timeline"]["tracks"]
        if track["id"] == "track-v2"
    )
    overlay_track["items"][0]["effects"] = effects
    target = tmp_path / "monitor_draft_effects.movix.json"
    target.write_text(json.dumps(document), encoding="utf-8")
    return _load_project_from(target)


def test_graphics_draft_replaces_only_its_own_object(tmp_path: Path) -> None:
    from tests.ui.support.preview_caption_project import preview_caption_projects
    from tests.ui.test_qt_preview_graphics_pixels import (
        GRAPHIC_DURATION_FRACTION,
        GRAPHIC_ID,
        GRAPHIC_START_FRACTION,
        _graphics_project,
        _solid_graphic_document,
    )

    document_path, _caption_project = preview_caption_projects(
        tmp_path, family="Segoe UI"
    )
    document = _solid_graphic_document(
        start=GRAPHIC_START_FRACTION,
        duration=GRAPHIC_DURATION_FRACTION,
        color={"red": 0, "green": 0, "blue": 0, "alpha": 255},
        opacity=Fraction(1),
    )
    target = _graphics_project(
        document_path, tmp_path / "graphics_draft_owner.movix.json",
        object_document=document,
    )
    project = _load_project_from(target)
    program = _program(project)
    at = Time.seconds(Fraction(7, 25))
    accepted = _projection(program)._graphics_request(at)[0]
    assert accepted.graphic.id == GRAPHIC_ID

    # The same object with one uncommitted property is shown instead.
    edited = dataclasses.replace(
        accepted.graphic,
        shape=dataclasses.replace(accepted.graphic.shape, opacity=Fraction(1, 2)),
    )
    draft = MonitorGraphicsDraft(GRAPHIC_ID, edited)
    drafted = _projection(program, draft)._graphics_request(at)[0]
    assert drafted.graphic is edited

    # A draft for another object identity is ignored, never re-targeted.
    stale = MonitorGraphicsDraft("graphic-other", edited)
    persisted = _projection(program, stale)._graphics_request(at)[0]
    assert persisted.graphic == accepted.graphic
    assert persisted.graphic is not edited

    # A video/audio draft leaves the graphics value alone entirely.
    video = MonitorVideoParameterDraft(_OVERLAY_CLIP, opacity=Fraction(1, 2))
    assert _projection(program, video)._graphics_request(at)[0].graphic == (
        accepted.graphic
    )


def test_closed_draft_value_set_is_enforced() -> None:
    from movix.app.monitor_draft import _require_monitor_draft

    assert _require_monitor_draft(None) is None
    draft = MonitorVideoParameterDraft("clip-overlay", opacity=Fraction(1, 2))
    assert _require_monitor_draft(draft) is draft
    with pytest.raises(TypeError):
        _require_monitor_draft(object())
    with pytest.raises(TypeError):
        _require_monitor_draft({"clip_id": "clip-overlay"})
    with pytest.raises(ValueError):
        MonitorVideoParameterDraft("", opacity=Fraction(1, 2))
    with pytest.raises(ValueError):
        MonitorVideoParameterDraft("clip-overlay", opacity=Fraction(3, 2))
    with pytest.raises(ValueError):
        MonitorAudioLevelDraft(
            "multi-audio-a1", clip_id="multi-audio-clip-a1",
        )
    with pytest.raises(ValueError):
        MonitorAudioLevelDraft(
            "multi-audio-a1",
            level_adjustment_db=Fraction(0),
            element_level_adjustment_db=Fraction(1),
        )


def test_coordinator_publishes_one_draft_and_keeps_the_project_untouched() -> None:
    project = _load_project("preview_project.movix.json")
    program = _program(project)
    snapshot = create_project_semantic_snapshot(project)
    device = FakeAudioDevice()
    coordinator = AVPreviewCoordinator(
        program=program,
        clock=FakePlaybackClock(),
        audio_device=device,
        audio_decoder=None,
        video_decoder=FakeVideoDecoder(),
        tuning=AVPlaybackTuning(),
    )
    try:
        state = coordinator.set_monitor_draft(
            MonitorVideoParameterDraft(
                _OVERLAY_CLIP, opacity=Fraction(1, 4),
            )
        )
        assert state.generation > 0
        # A repeated equal draft does not invalidate the current frame.
        assert coordinator.set_monitor_draft(
            MonitorVideoParameterDraft(
                _OVERLAY_CLIP, opacity=Fraction(1, 4),
            )
        ) is state
        cleared = coordinator.set_monitor_draft(None)
        assert cleared.generation > state.generation
        with pytest.raises(TypeError):
            coordinator.set_monitor_draft(object())
    finally:
        coordinator.close()
    assert create_project_semantic_snapshot(project) == snapshot


# ``multi_audio_project.movix.json``: track multi-audio-a1/a2, each with one
# Audio Element; time 2.5 s has both contributions in the same Program segment.
_AUDIO_TIME = Time.seconds(Fraction(5, 2))


def _audio_levels(projection: _ProgramPreviewProjection) -> dict[str, Fraction]:
    resolution = projection.resolve_audio_at(_AUDIO_TIME)
    contents = getattr(resolution, "contributions", None)
    if contents is None:
        contents = (resolution,)
    return {
        content.clip_id: content.level_db for content in contents
    }


def test_audio_draft_adjusts_only_its_own_track_and_element() -> None:
    program = _program(_load_project("multi_audio_project.movix.json"))
    accepted = _audio_levels(_projection(program))
    assert accepted == {
        "multi-audio-clip-a1": Fraction(0),
        "multi-audio-clip-a2": Fraction(0),
    }

    track_draft = MonitorAudioLevelDraft(
        "multi-audio-a1", level_adjustment_db=Fraction(-6),
    )
    assert _audio_levels(_projection(program, track_draft)) == {
        "multi-audio-clip-a1": Fraction(-6),
        "multi-audio-clip-a2": Fraction(0),
    }

    element_draft = MonitorAudioLevelDraft(
        "multi-audio-a2",
        clip_id="multi-audio-clip-a2",
        element_id="multi-audio-clip-a2-element",
        element_level_adjustment_db=Fraction(3),
    )
    assert _audio_levels(_projection(program, element_draft)) == {
        "multi-audio-clip-a1": Fraction(0),
        "multi-audio-clip-a2": Fraction(3),
    }

    # A Track draft plus an Element draft never mix two targets: the Element
    # part only applies when it belongs to the drafted Track.
    mismatched = MonitorAudioLevelDraft(
        "multi-audio-a1",
        level_adjustment_db=Fraction(-2),
        clip_id="multi-audio-clip-a2",
        element_id="multi-audio-clip-a2-element",
        element_level_adjustment_db=Fraction(7),
    )
    assert _audio_levels(_projection(program, mismatched)) == {
        "multi-audio-clip-a1": Fraction(-2),
        "multi-audio-clip-a2": Fraction(0),
    }

    zero = MonitorAudioLevelDraft(
        "multi-audio-a1",
        level_adjustment_db=Fraction(0),
        clip_id="multi-audio-clip-a1",
        element_id="multi-audio-clip-a1-element",
        element_level_adjustment_db=Fraction(0),
    )
    assert _audio_levels(_projection(program, zero)) == accepted


def test_video_draft_never_reaches_the_export_program_window() -> None:
    """The window Export plans from keeps the accepted values only."""

    program = _program(_load_project("preview_project.movix.json"))
    revisions = {
        dependency.source.asset_id: 1
        for dependency in program.source_dependencies
    }
    window = compile_full_program_window(program, source_revisions=revisions)
    accepted = next(
        sample
        for sample in window.video_samples_at(_OVERLAY_TIME)
        if sample.video.clip_id == _OVERLAY_CLIP
    )
    assert accepted.video.opacity == Fraction(1)
    assert accepted.video.transform == ClipTransform()

    draft = MonitorVideoParameterDraft(
        _OVERLAY_CLIP,
        transform=ClipTransform(scale=Fraction(2)),
        opacity=Fraction(1, 4),
    )
    drafted_layer = _overlay_layer(_projection(program, draft))
    assert drafted_layer.opacity == Fraction(1, 4)

    # The same immutable window (the Export source of truth) is unchanged: the
    # draft only ever existed in the Preview projection.
    still_accepted = next(
        sample
        for sample in window.video_samples_at(_OVERLAY_TIME)
        if sample.video.clip_id == _OVERLAY_CLIP
    )
    assert still_accepted.video.opacity == Fraction(1)
    assert still_accepted.video.transform == ClipTransform()
