"""A library placement creates its graphics lane and object atomically."""

from pathlib import Path

from movix.app import (
    AddGraphicsObjectCommandPayload,
    CommandId,
    CommandResultStatus,
    graphics_default_title,
)
from movix.core import Time
from tests.app.test_clip_blend_mode_commands import _dispatch, _open


def test_new_lane_and_object_are_one_edit_and_collision_is_atomic(
    tmp_path: Path,
) -> None:
    workspace, router, session, _, _ = _open(tmp_path)
    before = session.observe()
    payload = AddGraphicsObjectCommandPayload(
        track_id="graphics-drop", new_track_name="Titles",
        object=graphics_default_title(font_family="Arial"),
        start=Time.seconds(3), duration=Time.seconds(5),
    )
    result = _dispatch(
        router, payload, command_id=CommandId.EDIT_ADD_GRAPHICS_OBJECT,
    )
    assert result.status is CommandResultStatus.EXECUTED
    after = session.observe()
    track = after.project.timeline.graphics_tracks[0]
    assert track.id == "graphics-drop"
    assert track.graphics.objects[0].timeline_range.start == Time.seconds(3)
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    result = _dispatch(
        router, payload, command_id=CommandId.EDIT_ADD_GRAPHICS_OBJECT,
    )
    assert result.status is CommandResultStatus.OWNER_ERROR
    assert session.observe().editing == after.editing
    assert session.observe().state == after.state
