'''Program + real Export consume a pasted Clip copy unchanged.

OPEN-055: a copy is an ordinary Clip with the same Asset/Stream bindings,
source mapping and Clip-owned content, so Program evaluation and the real
PyAV Export backend must produce the same pixels for the original and the
pasted copy. The copy here comes from the app capture/paste planning plus the
editing PasteClipsEdit transaction, never from a hand-built Clip.
'''

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av

from movix.app import capture_clip_copy, paste_edit_for_plan, plan_clip_paste
from movix.core import (
    ClipColorAdjustments,
    ClipEffect,
    ClipEffectKind,
    CropEffectParams,
    FrameRate,
    Time,
)
from movix.core._clip import Clip
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
)
from movix.export import export_with_pyav
from movix.program import evaluate_program_at
from tests.app.test_track_add_remove import stage_session
from tests.export.backend_support import make_backend_project, make_backend_request
from tests.program._evaluation_support import make_correlation

_DURATION = Time.frames(6, FrameRate(25))
_SESSION = 'session-copy-export'


def _graded_project():
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_DURATION,
    )
    clip = project.timeline.get_clip('video-left')
    track = project.timeline.find_track_for_clip('video-left')
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=(
            ClipEffect(
                'effect-crop',
                ClipEffectKind.CROP,
                CropEffectParams(left=Fraction(1, 2)),
            ),
        ),
        color=ClipColorAdjustments(exposure_stops=Fraction(1, 2)),
    )
    project.edit_timeline(timeline_id)._replace_item(track, updated)
    return project, timeline_id


def _paste_copy(session, project, *, at: Time) -> str:
    capture = capture_clip_copy(
        project=project,
        session_id=_SESSION,
        selected_clip_ids=('video-left',),
        primary_clip_id='video-left',
    )
    assert not isinstance(capture, str), capture
    plan = plan_clip_paste(
        project=project,
        capture=capture,
        session_id=_SESSION,
        at=at,
        target_track_id='v1',
    )
    assert not isinstance(plan, str), plan
    result = session.editing.execute(
        ProjectEditRequest(
            session.observe().editing.version,
            (paste_edit_for_plan(plan),),
            'Paste Clips',
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    return plan.primary_clip_id


def test_program_layers_of_a_pasted_copy_match_the_source() -> None:
    project, _ = _graded_project()
    _, session = stage_session(project=project, suffix='copy-export')
    copied_id = _paste_copy(session, project, at=Time.frames(6, FrameRate(25)))
    fresh = session.observe().project

    source = evaluate_program_at(
        fresh,
        correlation=make_correlation(fresh),
        at=Time.frames(2, FrameRate(25)),
    )
    copied = evaluate_program_at(
        fresh,
        correlation=make_correlation(fresh),
        at=Time.frames(8, FrameRate(25)),
    )
    assert source.semantics.video_layers
    assert copied.semantics.video_layers
    original_layer = source.semantics.video_layers[0]
    copied_layer = copied.semantics.video_layers[0]
    assert copied_layer.clip_id == copied_id
    assert copied_layer.clip_id != original_layer.clip_id
    assert copied_layer.source.asset_id == original_layer.source.asset_id
    assert copied_layer.source.stream_id == original_layer.source.stream_id
    # The copy maps to the same source frame as the original at the same
    # Clip-local offset, and keeps the whole Clip-owned content.
    assert copied_layer.source_time == original_layer.source_time
    assert copied_layer.source_frame == original_layer.source_frame
    assert [
        (item.kind, item.params, item.enabled, item.mask)
        for item in copied_layer.effects
    ] == [
        (item.kind, item.params, item.enabled, item.mask)
        for item in original_layer.effects
    ]
    # The entry identities are independent, exactly like every other Clip-owned
    # object the copy re-identifies.
    assert {item.id for item in copied_layer.effects}.isdisjoint(
        {item.id for item in original_layer.effects}
    )
    assert copied_layer.color == original_layer.color
    assert copied_layer.transform == original_layer.transform


def test_real_export_of_a_pasted_copy_matches_the_source_frames(
    tmp_path: Path,
) -> None:
    project, timeline_id = _graded_project()
    _, session = stage_session(project=project, suffix='copy-export')
    _paste_copy(session, project, at=Time.frames(6, FrameRate(25)))
    exported = session.observe().project
    request = make_backend_request(
        exported, timeline_id, tmp_path / 'copy.mp4'
    )
    receipt = export_with_pyav(request)
    with av.open(str(receipt.target_path)) as container:
        frames = list(container.decode(container.streams.video[0]))
    assert len(frames) >= 12
    # The pasted copy starts exactly where the source ends with an identical
    # source window, so the exported copy region reproduces the source region.
    # H.264 is lossy and the two regions use different prediction contexts, so
    # the comparison allows the measured encode-side tolerance (max 16 of 255,
    # mean below 0.01) instead of byte equality.
    original = [
        bytes(frame.reformat(format='rgb24').planes[0]) for frame in frames[:6]
    ]
    copied = [
        bytes(frame.reformat(format='rgb24').planes[0]) for frame in frames[6:12]
    ]
    assert original[0] == copied[0]
    for first, second in zip(original, copied):
        differences = [abs(a - b) for a, b in zip(first, second)]
        assert max(differences) <= 16
        assert sum(differences) / len(differences) < 0.01