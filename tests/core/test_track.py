from dataclasses import FrozenInstanceError
from unittest import TestCase

from movix.core import (
    ErrorCode,
    FrameRate,
    Project,
    Track,
    TrackKind,
)

from tests.core.support import expect_core_error, make_empty_project


def make_editor():
    project = make_empty_project(name="Track contract", project_id="project-track")
    timeline = project.timeline
    return project.edit_timeline(timeline.id)


class TrackConstructionContractTests(TestCase):
    def test_track_preserves_fields_and_exposes_tuple_items(self) -> None:
        track = Track(
            id="track-v1",
            name="V1",
            kind=TrackKind.VIDEO,
            items=[],
        )
        self.assertEqual(track.id, "track-v1")
        self.assertEqual(track.name, "V1")
        self.assertEqual(track.kind, TrackKind.VIDEO)
        self.assertEqual(track.items, ())

    def test_track_validates_id_name_and_kind(self) -> None:
        invalid_cases = (
            ({"id": "", "name": "V1", "kind": TrackKind.VIDEO}, ErrorCode.INVALID_ID),
            ({"id": "v1", "name": 1, "kind": TrackKind.VIDEO}, ErrorCode.INVALID_TRACK),
            ({"id": "v1", "name": "V1", "kind": "video"}, ErrorCode.INVALID_TRACK),
        )
        for fields, error_code in invalid_cases:
            with self.subTest(fields=fields):
                with expect_core_error(self, error_code):
                    Track(items=(), **fields)  # type: ignore[arg-type]

    def test_track_metadata_is_copied_and_exposed_as_snapshot(self) -> None:
        source = {"movix.track": {"labels": ["primary"]}}
        track = Track(
            id="track-v1",
            name="V1",
            kind=TrackKind.VIDEO,
            items=(),
            metadata=source,
        )
        source["movix.track"]["labels"].append("changed")  # type: ignore[index,union-attr]
        self.assertEqual(track.metadata["movix.track"], {"labels": ["primary"]})
        with self.assertRaises(TypeError):
            track.metadata["movix.track"] = {}  # type: ignore[index]

    def test_track_rejects_invalid_metadata(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_METADATA):
            Track(
                id="track-v1",
                name="V1",
                kind=TrackKind.VIDEO,
                items=(),
                metadata={"unscoped": {}},
            )


class TrackEditingContractTests(TestCase):
    def test_add_track_appends_by_default_and_supports_insert_index(self) -> None:
        editor = make_editor()
        v1 = editor.add_track(
            track_id="track-v1", name="V1", kind=TrackKind.VIDEO
        )
        a1 = editor.add_track(
            track_id="track-a1",
            name="A1",
            kind=TrackKind.AUDIO,
            index=0,
        )
        self.assertEqual([track.id for track in editor.timeline.tracks], [a1.id, v1.id])

    def test_add_track_generates_id(self) -> None:
        editor = make_editor()
        track = editor.add_track(name="V1", kind=TrackKind.VIDEO)
        self.assertIsInstance(track.id, str)
        self.assertTrue(track.id)

    def test_add_track_rejects_duplicate_id_atomically(self) -> None:
        editor = make_editor()
        editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.VIDEO)
        before = editor.timeline.tracks
        with expect_core_error(self, ErrorCode.DUPLICATE_ID):
            editor.add_track(
                track_id="track-v1", name="Duplicate", kind=TrackKind.VIDEO
            )
        self.assertEqual(editor.timeline.tracks, before)

    def test_add_track_rejects_invalid_index_atomically(self) -> None:
        editor = make_editor()
        for index in (-1, 1):
            with self.subTest(index=index):
                with expect_core_error(self, ErrorCode.INVALID_TRACK_ORDER):
                    editor.add_track(
                        name="Invalid",
                        kind=TrackKind.VIDEO,
                        index=index,
                    )
                self.assertEqual(editor.timeline.tracks, ())

    def test_remove_empty_track_returns_removed_track(self) -> None:
        editor = make_editor()
        track = editor.add_track(
            track_id="track-v1", name="V1", kind=TrackKind.VIDEO
        )
        removed = editor.remove_track(track.id)
        self.assertEqual(removed, track)
        self.assertEqual(editor.timeline.tracks, ())

    def test_reorder_track_changes_order_without_changing_track(self) -> None:
        editor = make_editor()
        v1 = editor.add_track(
            track_id="track-v1", name="V1", kind=TrackKind.VIDEO
        )
        a1 = editor.add_track(
            track_id="track-a1", name="A1", kind=TrackKind.AUDIO
        )
        v2 = editor.add_track(
            track_id="track-v2", name="V2", kind=TrackKind.VIDEO
        )
        a2 = editor.add_track(
            track_id="track-a2", name="A2", kind=TrackKind.AUDIO
        )
        returned = editor.reorder_track(a2.id, 0)
        self.assertEqual(returned, a2)
        self.assertEqual(
            [track.id for track in editor.timeline.tracks],
            [v1.id, a2.id, v2.id, a1.id],
        )
        self.assertEqual(editor.timeline.get_track(v1.id), v1)
        self.assertEqual(editor.timeline.get_track(a2.id), a2)

    def test_reorder_rejects_invalid_ordinal_atomically(self) -> None:
        editor = make_editor()
        track = editor.add_track(
            track_id="track-v1", name="V1", kind=TrackKind.VIDEO
        )
        before = editor.timeline.tracks
        for target_ordinal in (True, -1, 1, 99):
            with self.subTest(target_ordinal=target_ordinal):
                with expect_core_error(self, ErrorCode.INVALID_TRACK_ORDER):
                    editor.reorder_track(track.id, target_ordinal)
                self.assertEqual(editor.timeline.tracks, before)


class TrackLockContractTests(TestCase):
    def test_track_lock_defaults_and_immutability(self) -> None:
        track = Track(id="track-v1", name="V1", kind=TrackKind.VIDEO)
        self.assertFalse(track.locked)
        self.assertTrue(track.sync_locked)

        locked = Track(
            id="track-v1",
            name="V1",
            kind=TrackKind.VIDEO,
            locked=True,
            sync_locked=False,
        )
        self.assertTrue(locked.locked)
        self.assertFalse(locked.sync_locked)
        with self.assertRaises(FrozenInstanceError):
            locked.locked = False  # type: ignore[misc]

    def test_track_rejects_non_boolean_lock_flags(self) -> None:
        invalid_cases = (
            {"locked": 1},
            {"locked": None},
            {"sync_locked": 0},
            {"sync_locked": "true"},
        )
        for fields in invalid_cases:
            with self.subTest(fields=fields):
                with expect_core_error(self, ErrorCode.INVALID_TRACK):
                    Track(  # type: ignore[arg-type]
                        id="track-v1",
                        name="V1",
                        kind=TrackKind.VIDEO,
                        **fields,
                    )

    def test_audio_mute_and_solo_default_and_persist(self) -> None:
        default = Track(id="track-a1", name="A1", kind=TrackKind.AUDIO)
        self.assertFalse(default.muted)
        self.assertFalse(default.soloed)

        controlled = Track(
            id="track-a1",
            name="A1",
            kind=TrackKind.AUDIO,
            muted=True,
            soloed=True,
        )
        self.assertTrue(controlled.muted)
        self.assertTrue(controlled.soloed)
        with self.assertRaises(FrozenInstanceError):
            controlled.muted = False  # type: ignore[misc]

    def test_non_audio_tracks_reject_mute_and_solo(self) -> None:
        invalid_cases = (
            {"kind": TrackKind.VIDEO, "muted": True},
            {"kind": TrackKind.VIDEO, "soloed": True},
            {"kind": TrackKind.SUBTITLE, "muted": True},
            {"kind": TrackKind.SUBTITLE, "soloed": True},
        )
        for fields in invalid_cases:
            with self.subTest(fields=fields):
                with expect_core_error(self, ErrorCode.INVALID_TRACK):
                    Track(  # type: ignore[arg-type]
                        id="track-x",
                        name="X",
                        **fields,
                    )

    def test_track_rejects_non_boolean_mute_and_solo(self) -> None:
        invalid_cases = (
            {"muted": 1},
            {"muted": None},
            {"soloed": 0},
            {"soloed": "true"},
        )
        for fields in invalid_cases:
            with self.subTest(fields=fields):
                with expect_core_error(self, ErrorCode.INVALID_TRACK):
                    Track(  # type: ignore[arg-type]
                        id="track-a1",
                        name="A1",
                        kind=TrackKind.AUDIO,
                        **fields,
                    )

    def test_editor_audio_mix_setters_preserve_other_state_and_reject_locked(self) -> None:
        editor = make_editor()
        editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.VIDEO)
        editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.AUDIO)

        muted = editor.set_track_mute("track-a1", True)
        self.assertTrue(muted.muted)
        self.assertFalse(muted.soloed)
        self.assertEqual(editor.timeline.get_track("track-a1").muted, True)

        soloed = editor.set_track_solo("track-a1", True)
        self.assertTrue(soloed.soloed)
        self.assertTrue(soloed.muted)

        with expect_core_error(self, ErrorCode.INVALID_TRACK):
            editor.set_track_mute("track-a1", 1)  # type: ignore[arg-type]
        with expect_core_error(self, ErrorCode.INVALID_TRACK):
            editor.set_track_solo("track-a1", 0)  # type: ignore[arg-type]
        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            editor.set_track_mute("track-v1", True)
        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            editor.set_track_solo("track-v1", True)
        # A false request on a non-Audio Track is still an illegal target, not
        # a silent no-op.
        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            editor.set_track_mute("track-v1", False)
        with expect_core_error(self, ErrorCode.TRACK_TYPE_MISMATCH):
            editor.set_track_solo("track-v1", False)

        editor.set_track_lock("track-a1", True)
        with expect_core_error(self, ErrorCode.TRACK_LOCKED):
            editor.set_track_mute("track-a1", False)
        with expect_core_error(self, ErrorCode.TRACK_LOCKED):
            editor.set_track_solo("track-a1", False)

    def test_editor_lock_setters_preserve_other_track_state(self) -> None:
        editor = make_editor()
        v1 = editor.add_track(
            track_id="track-v1", name="V1", kind=TrackKind.VIDEO
        )
        editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.AUDIO)
        self.assertIs(editor.set_track_lock(v1.id, False), v1)

        locked = editor.set_track_lock(v1.id, True)
        self.assertTrue(locked.locked)
        self.assertTrue(locked.sync_locked)
        self.assertEqual(editor.timeline.get_track(v1.id).locked, True)

        renamed = editor.rename_track(v1.id, "Primary")
        self.assertEqual(renamed.name, "Primary")
        self.assertTrue(renamed.locked)
        self.assertTrue(renamed.sync_locked)

        unlocked_sync = editor.set_track_sync_lock(v1.id, False)
        self.assertFalse(unlocked_sync.sync_locked)
        self.assertTrue(unlocked_sync.locked)

        with expect_core_error(self, ErrorCode.INVALID_TRACK):
            editor.set_track_lock(v1.id, "yes")  # type: ignore[arg-type]
        with expect_core_error(self, ErrorCode.INVALID_TRACK):
            editor.set_track_sync_lock(v1.id, 1)  # type: ignore[arg-type]
