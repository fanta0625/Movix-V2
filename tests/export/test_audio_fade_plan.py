"""Export consumes the Program-resolved Clip audio fade.

The plan must not re-derive the envelope: it carries the exact
``AudioFadeEnvelope`` Program resolved for each audio contribution, and the
backend hands the same value to the shared DSP (``tests/media`` owns the sample
evidence).
"""

from __future__ import annotations

from movix.core import (
    AudioFadeEnvelope,
    ClipAudioFade,
    Time,
    TimeRange,
)
from movix.export import ExportPresetId

from .support import build_test_export_plan, make_export_scenario


def _with_fade(scenario, fade: ClipAudioFade | None):
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    clip = scenario.project.timeline.get_clip("video-left")
    editor.remove_clip(clip.id)
    editor.insert_clip(
        scenario.video_track_id,
        type(clip)(
            clip.id,
            clip.name,
            clip.timeline_range,
            clip.elements,
            primary_element_id=clip.primary_element_id,
            compositing=clip.compositing,
            audio_fade=fade,
        ),
    )
    return scenario


def test_plan_carries_the_resolved_clip_fade() -> None:
    fade = ClipAudioFade(fade_in=Time(1, 2), fade_out=Time(1, 4))
    scenario = _with_fade(make_export_scenario(duration=Time.seconds(2)), fade)
    plan = build_test_export_plan(
        scenario.project, scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    audio = [
        contribution
        for segment in plan.segments
        for contribution in segment.audio_contributions
    ]
    assert audio
    envelope = AudioFadeEnvelope(
        fade=fade,
        clip_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    for contribution in audio:
        assert contribution.fade == envelope


def test_plan_without_a_fade_keeps_the_neutral_value() -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    plan = build_test_export_plan(
        scenario.project, scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    for segment in plan.segments:
        for contribution in segment.audio_contributions:
            assert contribution.fade is None
