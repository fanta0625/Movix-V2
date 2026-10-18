"""Export plans retain the exact same audio intent as Program Preview."""

from fractions import Fraction

from movix.core import AudioElementMix
from movix.export import ExportPresetId
from tests.export.support import build_test_export_plan, make_export_scenario


def test_export_plan_freezes_element_channels_and_combined_track_gain() -> None:
    scenario = make_export_scenario()
    project = scenario.project
    editor = project.edit_timeline(scenario.timeline_id)
    editor.set_audio_element_mix(
        "video-left", "audio-left-element",
        AudioElementMix(Fraction(3, 2), (1, 0)),
    )
    editor.set_track_audio_level(scenario.audio_track_id, Fraction(-4))
    plan = build_test_export_plan(
        project, scenario.timeline_id, ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    contribution = plan.segments[0].audio_contributions[0]
    assert contribution.level_db == Fraction(-5, 2)
    assert contribution.channels == (1, 0)
    editor.set_track_audio_level(scenario.audio_track_id, Fraction(12))
    assert contribution.level_db == Fraction(-5, 2)
