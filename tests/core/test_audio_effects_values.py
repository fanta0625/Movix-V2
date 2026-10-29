"""Persistent audio EQ/compressor/limiter values and their Project codec."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import (
    AudioCompressor,
    AudioElementEffects,
    AudioElementMix,
    AudioEqBand,
    AudioEqualizer,
    AudioLimiter,
    CoreError,
    ErrorCode,
    ProgramSettings,
    Time,
    TimeRange,
)
from movix.core._media_target import MediaPathFlavor
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._project_codec import project_to_dict

_CONTEXT = ProjectDocumentContext(
    MediaPathFlavor.POSIX, "/project/Edit.movix"
)


def _document(project):
    return project_to_dict(project, target_context=_CONTEXT)
from tests.core.support import (
    insert_media_clip,
    load_vector_project,
    make_scenario,
    round_trip_project,
)


def _scenario(mix: AudioElementMix, limiter: AudioLimiter | None = None):
    scenario = make_scenario()
    project = scenario.project
    if limiter is not None:
        project._replace_program_settings(
            replace(
                project.sequence.program_settings, audio_limiter=limiter
            )
        )
    clip = insert_media_clip(
        scenario.editor,
        project,
        track_id="track-a1",
        clip_id="audio-clip",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
    )
    scenario.editor.set_audio_element_mix(clip.id, clip.elements[0].id, mix)
    return project


def test_equalizer_band_ranges_are_closed() -> None:
    AudioEqBand(Fraction(20), Fraction(-24), Fraction(1, 10))
    AudioEqBand(Fraction(20_000), Fraction(24), Fraction(18))
    for field, value in (
        ("frequency_hz", Fraction(19)),
        ("frequency_hz", Fraction(20_001)),
        ("gain_db", Fraction(-25)),
        ("gain_db", Fraction(25)),
        ("q", Fraction(1, 11)),
        ("q", Fraction(19)),
    ):
        with pytest.raises(CoreError) as raised:
            AudioEqBand(**{field: value})
        assert raised.value.code is ErrorCode.INVALID_OPERATION


def test_compressor_and_limiter_ranges_are_closed() -> None:
    AudioCompressor(
        threshold_db=Fraction(-60),
        ratio=Fraction(20),
        attack_ms=Fraction(1, 10),
        release_ms=Fraction(2000),
        knee_db=Fraction(24),
        makeup_db=Fraction(24),
    )
    for field, value in (
        ("threshold_db", Fraction(1)),
        ("ratio", Fraction(0)),
        ("ratio", Fraction(21)),
        ("attack_ms", Fraction(0)),
        ("release_ms", Fraction(4)),
        ("knee_db", Fraction(25)),
        ("makeup_db", Fraction(25)),
    ):
        with pytest.raises(CoreError):
            AudioCompressor(**{field: value})
    AudioLimiter(ceiling_db=Fraction(-12), release_ms=Fraction(5))
    AudioLimiter(ceiling_db=Fraction(0), release_ms=Fraction(1000))
    for field, value in (
        ("ceiling_db", Fraction(1)),
        ("ceiling_db", Fraction(-13)),
        ("release_ms", Fraction(4)),
        ("release_ms", Fraction(1001)),
    ):
        with pytest.raises(CoreError):
            AudioLimiter(**{field: value})


def test_default_limiter_leaves_the_program_unprocessed() -> None:
    limiter = AudioLimiter()
    assert limiter.enabled is False
    assert limiter.is_identity
    project = make_scenario().project
    assert project.sequence.program_settings.audio_limiter == limiter


def test_flat_chain_is_the_documented_identity() -> None:
    flat = AudioElementEffects(
        equalizer=AudioEqualizer(),
        compressor=AudioCompressor(ratio=Fraction(1)),
    )
    assert flat.is_identity
    assert AudioElementMix(effects=flat).active_effects is None
    active = AudioElementEffects(
        equalizer=AudioEqualizer(
            peaking=AudioEqBand(Fraction(1_000), Fraction(6))
        )
    )
    assert not active.is_identity
    assert AudioElementMix(effects=active).active_effects is active


def test_bypass_keeps_parameters_and_becomes_identity() -> None:
    bypassed = AudioElementEffects(
        equalizer=AudioEqualizer(
            peaking=AudioEqBand(Fraction(1_000), Fraction(6), Fraction(1)),
            enabled=False,
        )
    )
    assert bypassed.is_identity
    assert bypassed.equalizer is not None
    assert bypassed.equalizer.peaking.gain_db == 6


def test_exact_values_round_trip_through_the_project_codec() -> None:
    effects = AudioElementEffects(
        equalizer=AudioEqualizer(
            low_shelf=AudioEqBand(Fraction(120), Fraction(-3), Fraction(7, 10)),
            peaking=AudioEqBand(
                Fraction(1_000), Fraction(5, 2), Fraction(3, 2)
            ),
            high_shelf=AudioEqBand(
                Fraction(8_000), Fraction(4), Fraction(7, 10)
            ),
        ),
        compressor=AudioCompressor(
            threshold_db=Fraction(-18),
            ratio=Fraction(4),
            attack_ms=Fraction(5),
            release_ms=Fraction(150),
            knee_db=Fraction(6),
            makeup_db=Fraction(2),
        ),
    )
    mix = AudioElementMix(Fraction(-6), (0, 0), effects)
    limiter = AudioLimiter(Fraction(-1, 2), Fraction(80), True)
    project = _scenario(mix, limiter)
    restored = round_trip_project(project)
    element = restored.timeline.get_clip("audio-clip").elements[0]
    assert element.mix == mix
    assert restored.sequence.program_settings.audio_limiter == limiter


def test_codec_rejects_unknown_stages_and_illegal_values() -> None:
    project = _scenario(
        AudioElementMix(
            effects=AudioElementEffects(equalizer=AudioEqualizer())
        )
    )
    document = _document(project)
    element = next(
        element
        for track in document["timeline"]["tracks"]
        for item in track["items"]
        if item.get("type") == "clip"
        for element in item["elements"]
        if element["kind"] == "audio"
    )
    element["mix"]["effects"]["limiter"] = {}
    with pytest.raises(Exception):
        load_vector_project(document)

    document = _document(project)
    element = next(
        element
        for track in document["timeline"]["tracks"]
        for item in track["items"]
        if item.get("type") == "clip"
        for element in item["elements"]
        if element["kind"] == "audio"
    )
    element["mix"]["effects"]["equalizer"]["peaking"]["q"]["numerator"] = 0
    with pytest.raises(Exception):
        load_vector_project(document)

    document = _document(project)
    element = next(
        element
        for track in document["timeline"]["tracks"]
        for item in track["items"]
        if item.get("type") == "clip"
        for element in item["elements"]
        if element["kind"] == "audio"
    )
    element["mix"]["effects"]["equalizer"]["peaking"]["gain_db"] = {
        "numerator": 100,
        "denominator": 1,
    }
    with pytest.raises(Exception):
        load_vector_project(document)


def test_a_document_without_a_limiter_still_loads_as_unprocessed() -> None:
    project = _scenario(AudioElementMix())
    document = _document(project)
    del document["sequence"]["program_settings"]["audio_limiter"]
    restored = load_vector_project(document)
    assert restored.sequence.program_settings.audio_limiter == AudioLimiter()


def test_effects_survive_a_core_timeline_copy() -> None:
    effects = AudioElementEffects(
        compressor=AudioCompressor(threshold_db=Fraction(-20))
    )
    project = _scenario(AudioElementMix(Fraction(3), None, effects))
    clone = project._clone_for_edit()
    assert (
        clone.timeline.get_clip("audio-clip").elements[0].mix
        == project.timeline.get_clip("audio-clip").elements[0].mix
    )


def test_mix_rejects_a_non_effects_value() -> None:
    with pytest.raises(CoreError) as raised:
        AudioElementMix(effects="nope")
    assert raised.value.code is ErrorCode.INVALID_OPERATION


def test_limiter_is_program_settings_owned_and_validated() -> None:
    with pytest.raises(CoreError):
        ProgramSettings(
            make_scenario().project.sequence.program_settings.edit_rate,
            make_scenario().project.sequence.program_settings.canvas,
            audio_limiter="nope",
        )


def _unused(_: Path) -> None:  # pragma: no cover - keeps imports explicit
    return None
