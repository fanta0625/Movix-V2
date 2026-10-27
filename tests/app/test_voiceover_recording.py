"""Voiceover recording lifecycle, admission and placement (``AUD-UC-002``).

These tests own the app boundary the real microphone adapter feeds:

* the recording state machine and the candidate WAV files it publishes,
* the one content transaction that admits a candidate as Project media and
  places it on an explicitly chosen Media Track,
* the failure/cancel/cleanup rules that must leave zero partial Assets, Clips,
  history entries or files behind.

Injected PCM stands in for a physical microphone. It proves the logic and the
sample-exact file/Project wiring only; it is not physical capture evidence.
"""

from __future__ import annotations

import math
import struct
import wave
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import TimelineEditCoordinator
from movix.app.target_patch import MediaDropNewTrack
from movix.app.voiceover import (
    VoiceoverAdmission,
    VoiceoverCandidate,
    VoiceoverCommitRequest,
    VoiceoverDevice,
    VoiceoverFormat,
    VoiceoverOwner,
    VoiceoverPhase,
    VoiceoverRecorder,
    VoiceoverRecordingError,
    admit_voiceover_audio,
    plan_voiceover_placement,
)
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TrackKind,
)
from tests.app.test_track_add_remove import stage_session

_RATE = 48_000
_OWNER = VoiceoverOwner("tab-a", "session-a")
_OTHER = VoiceoverOwner("tab-b", "session-b")


class _FakePort:
    """Minimal capture port: it only reports devices and returns a format."""

    def __init__(
        self,
        devices: tuple[VoiceoverDevice, ...] = (
            VoiceoverDevice("mic-1", "Test Microphone"),
        ),
        audio_format: VoiceoverFormat = VoiceoverFormat(_RATE, 1),
        *,
        open_error: BaseException | None = None,
    ) -> None:
        self._devices = devices
        self._format = audio_format
        self._open_error = open_error
        self.opened: list[str] = []
        self.capture_ids: list[int] = []
        self.closed = 0

    def devices(self) -> tuple[VoiceoverDevice, ...]:
        return self._devices

    def open(self, device_key: str, capture_id: int) -> VoiceoverFormat:
        if self._open_error is not None:
            raise self._open_error
        self.opened.append(device_key)
        self.capture_ids.append(capture_id)
        return self._format

    def close(self) -> None:
        self.closed += 1


def _pcm(frames: int, *, rate: int = _RATE, frequency: int = 440) -> bytes:
    return b"".join(
        struct.pack("<h", int(3_000 * math.sin(2 * math.pi * frequency * i / rate)))
        for i in range(frames)
    )


def _recorder(tmp_path: Path, port: _FakePort | None = None) -> VoiceoverRecorder:
    return VoiceoverRecorder(tmp_path / "recordings", port or _FakePort())


def _record(
    recorder: VoiceoverRecorder,
    *,
    owner: VoiceoverOwner = _OWNER,
    frames: int = _RATE,
    device_key: str = "mic-1",
) -> VoiceoverCandidate:
    observation = recorder.begin(owner, device_key)
    assert observation.capture_id is not None
    recorder.append_pcm(observation.capture_id, _pcm(frames))
    candidate = recorder.stop(owner)
    assert candidate is not None
    return candidate


def _project() -> Project:
    return Project.create(
        name="Voiceover Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )


def _wav_frames(path: Path) -> tuple[int, int, int, bytes]:
    with wave.open(str(path), "rb") as reader:
        return (
            reader.getnchannels(),
            reader.getsampwidth(),
            reader.getframerate(),
            reader.readframes(reader.getnframes()),
        )


# ---------------------------------------------------------------------------
# Candidate lifecycle
# ---------------------------------------------------------------------------


def test_recording_writes_exact_pcm_candidate(tmp_path: Path) -> None:
    port = _FakePort()
    recorder = _recorder(tmp_path, port)
    owner = _OWNER
    assert recorder.observe(owner).phase is VoiceoverPhase.IDLE

    started = recorder.begin(owner, "mic-1")
    capture_id = started.capture_id
    assert capture_id is not None
    assert recorder.active_capture_id() == capture_id
    recording = recorder.observe(owner)
    assert recording.phase is VoiceoverPhase.RECORDING
    assert recording.device == VoiceoverDevice("mic-1", "Test Microphone")
    assert recording.format == VoiceoverFormat(_RATE, 1)
    # One chunk split in the middle of a frame must not lose or invent samples.
    payload = _pcm(_RATE)
    assert recorder.append_pcm(capture_id, payload[:1]) is False
    assert recorder.append_pcm(capture_id, payload[1:999]) is True
    assert recorder.append_pcm(capture_id, payload[999:_RATE]) is True
    assert recorder.append_pcm(capture_id, payload[_RATE:]) is True
    assert recorder.observe(owner).elapsed == Time(_RATE, _RATE)

    candidate = recorder.stop(owner)
    assert candidate is not None
    assert candidate.duration == Time(1, 1)
    assert candidate.path.parent == (tmp_path / "recordings").resolve()
    assert candidate.path.is_file()
    channels, width, rate, frames = _wav_frames(candidate.path)
    assert (channels, width, rate) == (1, 2, _RATE)
    assert frames == payload
    ready = recorder.observe(owner)
    assert ready.phase is VoiceoverPhase.READY
    assert ready.candidate == candidate
    assert ready.error_code is None


def test_stale_chunks_after_stop_are_ignored(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder, frames=4_800)
    size = candidate.path.stat().st_size
    stale_id = recorder.active_capture_id()
    assert stale_id is None
    # A finished capture has no running identity, so an old one is rejected.
    assert recorder.append_pcm(1, _pcm(4_800)) is False
    assert candidate.path.stat().st_size == size
    assert recorder.observe(_OWNER).candidate == candidate


def test_device_loss_keeps_the_captured_part(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    started = recorder.begin(_OWNER, "mic-1")
    capture_id = started.capture_id
    assert capture_id is not None
    recorder.append_pcm(capture_id, _pcm(9_600))
    observation = recorder.report_failure(
        capture_id, "voiceover_device_lost", "device removed",
    )
    assert observation is not None
    assert observation.phase is VoiceoverPhase.READY
    assert observation.error_code == "voiceover_device_lost"
    assert observation.truncated is True
    candidate = observation.candidate
    assert candidate is not None
    assert candidate.duration == Time(9_600, _RATE)
    _, _, _, frames = _wav_frames(candidate.path)
    assert len(frames) == 9_600 * 2
    # A late report for a finished capture cannot change anything.
    # The same identity can never re-terminate a capture that already ended.
    assert recorder.report_failure(capture_id, "voiceover_device_lost", "again") is None
    after = recorder.observe(_OWNER)
    assert after.candidate == candidate
    assert after.error_code == "voiceover_device_lost"


def test_device_loss_without_frames_reports_failure_only(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    started = recorder.begin(_OWNER, "mic-1")
    capture_id = started.capture_id
    assert capture_id is not None
    observation = recorder.report_failure(
        capture_id, "voiceover_device_lost", "device removed",
    )
    assert observation is not None
    assert observation.phase is VoiceoverPhase.FAILED
    assert observation.candidate is None
    assert observation.error_code == "voiceover_device_lost"
    assert list((tmp_path / "recordings").glob("*.wav")) == []


def test_empty_stop_reports_failure_and_removes_the_file(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.begin(_OWNER, "mic-1")
    assert recorder.stop(_OWNER) is None
    observation = recorder.observe(_OWNER)
    assert observation.phase is VoiceoverPhase.FAILED
    assert observation.error_code == "voiceover_empty_recording"
    assert list((tmp_path / "recordings").glob("*.wav")) == []


def test_write_failure_aborts_without_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _recorder(tmp_path)
    started = recorder.begin(_OWNER, "mic-1")
    capture_id = started.capture_id
    assert capture_id is not None

    def _fail_write(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(wave.Wave_write, "writeframesraw", _fail_write)
    with pytest.raises(VoiceoverRecordingError) as error:
        recorder.append_pcm(capture_id, _pcm(480))
    assert error.value.code == "voiceover_write_failed"
    assert recorder.active_owner() is None
    observation = recorder.observe(_OWNER)
    assert observation.phase is VoiceoverPhase.FAILED
    assert observation.error_code == "voiceover_write_failed"
    assert list((tmp_path / "recordings").glob("*.wav")) == []


def test_unknown_device_is_a_typed_failure(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    with pytest.raises(VoiceoverRecordingError) as error:
        recorder.begin(_OWNER, "missing-mic")
    assert error.value.code == "voiceover_device_missing"
    assert recorder.observe(_OWNER).error_code == "voiceover_device_missing"
    assert recorder.observe(_OWNER).phase is VoiceoverPhase.FAILED


def test_one_capture_at_a_time_is_application_wide(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    recorder.begin(_OWNER, "mic-1")
    with pytest.raises(VoiceoverRecordingError) as error:
        recorder.begin(_OTHER, "mic-1")
    assert error.value.code == "voiceover_already_recording"
    assert recorder.active_owner() == _OWNER


def test_recording_requires_a_usable_directory() -> None:
    recorder = VoiceoverRecorder(None, _FakePort())
    with pytest.raises(VoiceoverRecordingError) as error:
        recorder.begin(_OWNER, "mic-1")
    assert error.value.code == "voiceover_capture_unavailable"


def test_rerecord_replaces_the_previous_candidate(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    first = _record(recorder, frames=2_400)
    second = _record(recorder, frames=1_200)
    assert second.path != first.path
    assert first.path.exists() is False
    assert recorder.observe(_OWNER).candidate == second
    assert len(list((tmp_path / "recordings").glob("*.wav"))) == 1


def test_failed_start_keeps_the_existing_candidate(tmp_path: Path) -> None:
    port = _FakePort()
    recorder = _recorder(tmp_path, port)
    candidate = _record(recorder, frames=2_400)
    port._open_error = VoiceoverRecordingError(
        "voiceover_capture_unavailable", "device busy",
    )
    with pytest.raises(VoiceoverRecordingError):
        recorder.begin(_OWNER, "mic-1")
    assert recorder.candidate_for(_OWNER) == candidate
    assert candidate.path.exists() is True


def test_discard_only_removes_the_requesting_owners_candidate(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    first = _record(recorder, owner=_OWNER, frames=2_400)
    second = _record(recorder, owner=_OTHER, frames=2_400)
    assert recorder.discard(_OWNER) is True
    assert first.path.exists() is False
    assert second.path.exists() is True
    assert recorder.observe(_OWNER).phase is VoiceoverPhase.IDLE
    assert recorder.observe(_OTHER).phase is VoiceoverPhase.READY


def test_discard_stops_a_running_capture_and_deletes_its_file(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    started = recorder.begin(_OWNER, "mic-1")
    capture_id = started.capture_id
    assert capture_id is not None
    recorder.append_pcm(capture_id, _pcm(960))
    partial = next((tmp_path / "recordings").glob("*.wav"))
    assert recorder.discard(_OWNER) is True
    assert recorder.active_owner() is None
    assert partial.exists() is False
    assert recorder.observe(_OWNER).phase is VoiceoverPhase.IDLE


def test_consume_releases_the_candidate_and_keeps_the_media_file(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder)
    assert recorder.consume(_OWNER) == candidate
    assert candidate.path.is_file() is True
    assert recorder.observe(_OWNER).phase is VoiceoverPhase.IDLE


def test_close_stops_capture_and_removes_unconfirmed_candidates(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    first = _record(recorder, owner=_OWNER, frames=1_200)
    second = _record(recorder, owner=_OTHER, frames=1_200)
    started = recorder.begin(_OTHER, "mic-1")
    assert started.capture_id is not None
    recorder.append_pcm(started.capture_id, _pcm(480))
    recorder.close()
    assert recorder.closed is True
    assert first.path.exists() is False
    assert second.path.exists() is False
    assert list((tmp_path / "recordings").glob("*.wav")) == []
    with pytest.raises(VoiceoverRecordingError):
        recorder.begin(_OWNER, "mic-1")


def test_late_chunk_from_a_finished_capture_never_reaches_the_next_take(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    first = recorder.begin(_OWNER, "mic-1")
    first_id = first.capture_id
    assert first_id is not None
    recorder.append_pcm(first_id, _pcm(2_400))
    assert recorder.stop(_OWNER) is not None

    second = recorder.begin(_OWNER, "mic-1")
    second_id = second.capture_id
    assert second_id is not None and second_id != first_id

    # A chunk that still belongs to the stopped take is rejected and must not
    # become the new take's audio.
    assert recorder.append_pcm(first_id, _pcm(4_800)) is False
    assert recorder.observe(_OWNER).elapsed == Time.zero()

    recorder.append_pcm(second_id, _pcm(1_200))
    candidate = recorder.stop(_OWNER)
    assert candidate is not None
    assert candidate.duration == Time(1_200, _RATE)


def test_late_failure_from_a_finished_capture_cannot_end_the_next_take(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    first = recorder.begin(_OWNER, "mic-1")
    first_id = first.capture_id
    assert first_id is not None
    recorder.append_pcm(first_id, _pcm(2_400))
    recorder.stop(_OWNER)

    second = recorder.begin(_OWNER, "mic-1")
    second_id = second.capture_id
    assert second_id is not None
    recorder.append_pcm(second_id, _pcm(2_400))

    assert recorder.report_failure(
        first_id, "voiceover_device_lost", "late report for the old take",
    ) is None
    running = recorder.observe(_OWNER)
    assert running.phase is VoiceoverPhase.RECORDING
    assert running.capture_id == second_id
    assert recorder.active_capture_id() == second_id

    candidate = recorder.stop(_OWNER)
    assert candidate is not None
    assert candidate.duration == Time(2_400, _RATE)
    assert recorder.observe(_OWNER).error_code is None


def test_cross_tab_take_ignores_the_previous_tabs_late_callbacks(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    first = recorder.begin(_OWNER, "mic-1")
    first_id = first.capture_id
    assert first_id is not None
    recorder.append_pcm(first_id, _pcm(2_400))
    first_candidate = recorder.stop(_OWNER)
    assert first_candidate is not None
    before = recorder.observe(_OWNER)

    other = recorder.begin(_OTHER, "mic-1")
    other_id = other.capture_id
    assert other_id is not None and other_id != first_id
    recorder.append_pcm(other_id, _pcm(1_200))

    # The finished tab's deliveries (audio and failure) touch nothing.
    assert recorder.append_pcm(first_id, _pcm(9_600)) is False
    assert recorder.report_failure(
        first_id, "voiceover_device_lost", "late report",
    ) is None
    assert recorder.active_capture_id() == other_id
    assert recorder.observe(_OTHER).elapsed == Time(1_200, _RATE)
    after = recorder.observe(_OWNER)
    assert after.phase is VoiceoverPhase.READY
    assert after.candidate == first_candidate
    assert after.error_code == before.error_code is None

    candidate = recorder.stop(_OTHER)
    assert candidate is not None
    assert candidate.duration == Time(1_200, _RATE)


def test_callbacks_after_discard_and_close_are_ignored(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    started = recorder.begin(_OWNER, "mic-1")
    capture_id = started.capture_id
    assert capture_id is not None
    recorder.append_pcm(capture_id, _pcm(2_400))
    assert recorder.discard(_OWNER) is True

    assert recorder.append_pcm(capture_id, _pcm(2_400)) is False
    assert recorder.report_failure(
        capture_id, "voiceover_device_lost", "late report",
    ) is None
    after_discard = recorder.observe(_OWNER)
    assert after_discard.phase is VoiceoverPhase.IDLE
    assert after_discard.error_code is None

    # Same rule after the recorder itself closed.
    recorder.close()
    assert recorder.append_pcm(capture_id, _pcm(2_400)) is False
    assert recorder.report_failure(
        capture_id, "voiceover_device_lost", "late report",
    ) is None
    assert recorder.observe(_OWNER).phase is VoiceoverPhase.IDLE


def test_every_ending_identity_stops_device_delivery(tmp_path: Path) -> None:
    port = _FakePort()
    recorder = _recorder(tmp_path, port)

    started = recorder.begin(_OWNER, "mic-1")
    assert started.capture_id is not None
    assert port.opened == ["mic-1"]
    recorder.append_pcm(started.capture_id, _pcm(960))
    assert recorder.stop(_OWNER) is not None
    assert port.closed == 1

    # A second take gets a fresh identity and its own device session.
    second = recorder.begin(_OWNER, "mic-1")
    assert second.capture_id is not None and second.capture_id > started.capture_id
    assert recorder.discard(_OWNER) is True
    assert port.closed == 2

    # Recorder close is idempotent for the adapter.
    recorder.close()
    recorder.close()
    assert port.closed == 3


# ---------------------------------------------------------------------------
# Admission
# ---------------------------------------------------------------------------


def test_admission_builds_one_audio_asset_with_a_baseline(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder, frames=_RATE)
    project = _project()
    before = project.to_dict(
        target_context=_target_context(tmp_path),
    )
    admission = admit_voiceover_audio(
        candidate=candidate, project=project, name="Voiceover 1",
    )
    assert isinstance(admission, VoiceoverAdmission)
    asset = admission.asset
    assert asset.name == "Voiceover 1"
    assert len(asset.streams) == 1
    stream = asset.streams[0]
    assert stream.sample_rate == _RATE
    assert stream.duration == Time(1, 1)
    assert asset.confirmed_stream_ids == (stream.id,)
    assert asset.expected_media_baseline is not None
    assert (
        asset.semantic_media_target.normalized_absolute_path
        == str(candidate.path.resolve()).replace("\\", "/")
    )
    # Admission never writes the live Project.
    assert project.to_dict(target_context=_target_context(tmp_path)) == before


def test_admission_rejects_a_missing_candidate(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder)
    candidate.path.unlink()
    with pytest.raises(VoiceoverRecordingError) as error:
        admit_voiceover_audio(
            candidate=candidate, project=_project(), name="Voiceover",
        )
    assert error.value.code == "voiceover_candidate_missing"


def test_admission_rejects_a_replaced_file(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder)
    candidate.path.write_bytes(b"not a media file")
    with pytest.raises(VoiceoverRecordingError) as error:
        admit_voiceover_audio(
            candidate=candidate, project=_project(), name="Voiceover",
        )
    assert error.value.code in {"voiceover_probe_failed", "voiceover_stream_invalid"}


# ---------------------------------------------------------------------------
# Placement and the single content transaction
# ---------------------------------------------------------------------------


def test_placement_uses_the_playhead_and_floors_to_the_edit_grid(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder, frames=_RATE + 960)  # 1.02 s
    project = _project()
    admission = admit_voiceover_audio(
        candidate=candidate, project=project, name="Voiceover",
    )
    placement = plan_voiceover_placement(
        project=project,
        asset=admission.asset,
        at=Time(13, 25) + Time(1, 100),
        track_id="track-voice",
    )
    assert placement.at == Time(13, 25)
    assert placement.request.track_id == "track-voice"
    component = placement.request.components[0]
    # 1.02 s at 25 fps floors to 25 whole frames, never past the recording.
    assert component.asset_range.duration == Time(1, 1)
    assert placement.request.name == "Voiceover"


def test_placement_rejects_a_recording_shorter_than_one_frame(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder, frames=480)  # 0.01 s
    project = _project()
    admission = admit_voiceover_audio(
        candidate=candidate, project=project, name="Voiceover",
    )
    with pytest.raises(VoiceoverRecordingError) as error:
        plan_voiceover_placement(
            project=project,
            asset=admission.asset,
            at=Time.zero(),
            track_id="track-voice",
        )
    assert error.value.code == "voiceover_recording_too_short"


def test_commit_imports_and_places_in_one_transaction(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder, frames=_RATE)
    _, session = stage_session(suffix="voiceover", project=_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial = coordinator.observe()
    admission = admit_voiceover_audio(
        candidate=candidate, project=initial.project, name="Voiceover 1",
    )
    track_id = "track-voice"
    placement = plan_voiceover_placement(
        project=initial.project,
        asset=admission.asset,
        at=Time(13, 25),
        track_id=track_id,
    )
    result = coordinator.place(
        request=placement.request,
        at=placement.at,
        new_tracks=(
            MediaDropNewTrack(track_id=track_id, kind=TrackKind.MEDIA, name=""),
        ),
        expected=initial.editing.version,
        import_assets=(admission.asset,),
        name="Add voiceover",
    )
    assert result.status.value == "committed"
    after = coordinator.observe()
    assert [asset.id for asset in after.project.assets] == [admission.asset.id]
    track = after.project.timeline.get_track(track_id)
    assert track.kind is TrackKind.MEDIA
    assert after.project.sequence.main_media_track_id == track_id
    clip = after.project.timeline.clips[0]
    assert clip.timeline_range.start == Time(13, 25)
    assert clip.timeline_range.duration == Time(1, 1)
    element = clip.elements[0]
    assert element.asset_id == admission.asset.id
    assert after.editing.history.entry_count == 1
    assert after.state.is_dirty is True

    # Undo removes the Clip, the Track and the Asset together.
    session.editing.undo(expected=after.editing.version)
    undone = coordinator.observe()
    assert undone.project.assets == ()
    assert undone.project.timeline.tracks == ()
    assert undone.project.sequence.main_media_track_id is None
    assert undone.state.is_dirty is False

    session.editing.redo(expected=undone.editing.version)
    redone = coordinator.observe()
    assert [asset.id for asset in redone.project.assets] == [admission.asset.id]
    assert len(redone.project.timeline.clips) == 1


def test_commit_survives_save_and_reopen(tmp_path: Path) -> None:
    recorder = _recorder(tmp_path)
    candidate = _record(recorder)
    _, session = stage_session(suffix="voiceover-save", project=_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial = coordinator.observe()
    admission = admit_voiceover_audio(
        candidate=candidate, project=initial.project, name="Voiceover 1",
    )
    track_id = "track-voice"
    placement = plan_voiceover_placement(
        project=initial.project,
        asset=admission.asset,
        at=Time(4, 25),
        track_id=track_id,
    )
    coordinator.place(
        request=placement.request,
        at=placement.at,
        new_tracks=(
            MediaDropNewTrack(track_id=track_id, kind=TrackKind.MEDIA, name=""),
        ),
        expected=initial.editing.version,
        import_assets=(admission.asset,),
        name="Add voiceover",
    )
    saved = tmp_path / "voiceover.movix.json"
    coordinator.observe().project.save_json(str(saved))
    reopened = Project.load_json(str(saved))
    assets = reopened.assets
    assert [asset.name for asset in assets] == ["Voiceover 1"]
    assert reopened.timeline.clips[0].timeline_range.start == Time(4, 25)
    assert reopened.timeline.clips[0].elements[0].asset_id == assets[0].id


def test_overlapping_placement_rejects_the_whole_transaction(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    _, session = stage_session(suffix="voiceover-overlap", project=_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial = coordinator.observe()
    track_id = "track-voice"
    first_candidate = _record(recorder, frames=_RATE)
    first = admit_voiceover_audio(
        candidate=first_candidate, project=initial.project, name="Take 1",
    )
    placement = plan_voiceover_placement(
        project=initial.project,
        asset=first.asset,
        at=Time.zero(),
        track_id=track_id,
    )
    coordinator.place(
        request=placement.request,
        at=placement.at,
        new_tracks=(
            MediaDropNewTrack(track_id=track_id, kind=TrackKind.MEDIA, name=""),
        ),
        expected=initial.editing.version,
        import_assets=(first.asset,),
        name="Add voiceover",
    )
    before = coordinator.observe()
    second_candidate = _record(recorder, frames=_RATE)
    second = admit_voiceover_audio(
        candidate=second_candidate, project=before.project, name="Take 2",
    )
    overlap = plan_voiceover_placement(
        project=before.project,
        asset=second.asset,
        at=Time(12, 25),
        track_id=track_id,
    )
    result = coordinator.place(
        request=overlap.request,
        at=overlap.at,
        expected=before.editing.version,
        import_assets=(second.asset,),
        name="Add voiceover",
    )
    assert result.status.value == "rejected"
    after = coordinator.observe()
    assert after.project.assets == before.project.assets
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing.history.entry_count == before.editing.history.entry_count


def test_locked_target_track_rejects_without_side_effects(
    tmp_path: Path,
) -> None:
    recorder = _recorder(tmp_path)
    project = _project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-voice")
    editor.set_track_locked("track-voice", locked=True)
    _, session = stage_session(suffix="voiceover-locked", project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    initial = coordinator.observe()
    candidate = _record(recorder)
    admission = admit_voiceover_audio(
        candidate=candidate, project=initial.project, name="Voiceover",
    )
    placement = plan_voiceover_placement(
        project=initial.project,
        asset=admission.asset,
        at=Time.zero(),
        track_id="track-voice",
    )
    result = coordinator.place(
        request=placement.request,
        at=placement.at,
        expected=initial.editing.version,
        import_assets=(admission.asset,),
        name="Add voiceover",
    )
    assert result.status.value == "rejected"
    after = coordinator.observe()
    assert after.project.assets == ()
    assert after.semantic_snapshot == initial.semantic_snapshot


def test_commit_request_requires_the_owner_and_a_revision() -> None:
    candidate = VoiceoverCandidate(
        owner=_OWNER,
        path=Path("E:/recordings/voiceover.wav"),
        device=VoiceoverDevice("mic-1", "Test Microphone"),
        format=VoiceoverFormat(_RATE, 1),
        frame_bytes=_RATE * 2,
    )
    request = VoiceoverCommitRequest(
        owner=_OWNER,
        candidate=candidate,
        at=Time(2, 25),
        track_id=None,
        asset_name="Voiceover",
        clip_name="Voiceover",
        project_revision=3,
    )
    assert request.creates_track is True
    with pytest.raises(ValueError):
        VoiceoverCommitRequest(
            owner=_OTHER,
            candidate=candidate,
            at=Time(2, 25),
            track_id=None,
            asset_name="Voiceover",
            clip_name="Voiceover",
            project_revision=3,
        )


def _target_context(root: Path) -> object:
    from movix.core._media_locator_codec import ProjectDocumentContext
    from movix.core import MediaPathFlavor

    return ProjectDocumentContext(
        MediaPathFlavor.WINDOWS,
        str((root / "project.movix.json").resolve()).replace("\\", "/"),
    )
