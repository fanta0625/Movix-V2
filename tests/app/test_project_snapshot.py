from __future__ import annotations

from copy import deepcopy

import pytest

from movix.app import ProjectSnapshot, create_project_snapshot
from movix.core import Project

from tests.core.support import make_linked_av_scenario


def test_normalized_snapshot_ignores_object_order_and_pretty_whitespace() -> None:
    project = _project()
    canonical = project.to_dict()
    reordered = _reverse_object_keys(canonical)

    compact_project = Project.from_dict(canonical)
    reordered_project = Project.from_dict(reordered)

    assert create_project_snapshot(compact_project) == create_project_snapshot(
        reordered_project
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "project_id",
        "project_name",
        "project_metadata",
        "asset_id",
        "asset_name",
        "asset_uri",
        "asset_metadata",
        "video_stream_id",
        "video_duration",
        "stream_offsets",
        "video_rate",
        "video_transform",
        "video_binding",
        "audio_stream_id",
        "audio_sample_rate",
        "timeline_id",
        "timeline_name",
        "timeline_rate",
        "timeline_metadata",
        "video_track_id",
        "video_track_name",
        "clip_ids",
        "clip_names",
        "clip_metadata",
        "link_id",
    ],
)
def test_each_persistent_project_field_family_changes_snapshot(
    mutation: str,
) -> None:
    project = _project()
    before = create_project_snapshot(project)
    document = deepcopy(project.to_dict())

    _mutate_valid_document(document, mutation)
    changed = Project.from_dict(document)

    assert not before.matches(create_project_snapshot(changed))


def test_non_persistent_ui_and_transport_state_do_not_enter_snapshot() -> None:
    project = _project()
    before = create_project_snapshot(project)
    ui_state = {
        "selection": "clip-video-left",
        "theme": "dark",
        "canvas": "portrait",
        "window": (1440, 900),
    }
    transport_state = {
        "playhead": "3/2",
        "preview_generation": 18,
        "export_progress": 0.75,
    }

    ui_state.update(selection=None, theme="light")
    transport_state.update(playhead="7/3", preview_generation=19)

    assert ui_state and transport_state
    assert create_project_snapshot(project) == before


def test_matching_hash_still_requires_matching_normalized_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Digest:
        def hexdigest(self) -> str:
            return "0" * 64

    monkeypatch.setattr(
        "movix.app.project_snapshot.hashlib.sha256",
        lambda payload: _Digest(),
    )
    first = create_project_snapshot(_project())
    changed_document = deepcopy(_project().to_dict())
    changed_document["name"] = "Different"
    second = create_project_snapshot(Project.from_dict(changed_document))

    assert first.sha256 == second.sha256
    assert first.normalized_bytes != second.normalized_bytes
    assert not first.matches(second)


def test_snapshot_rejects_a_signature_that_does_not_match_its_bytes() -> None:
    with pytest.raises(ValueError, match="does not match"):
        ProjectSnapshot(b"{}", "0" * 64)


def _project() -> Project:
    return make_linked_av_scenario(
        video_bound=False,
        audio_bound=False,
    ).project


def _reverse_object_keys(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: _reverse_object_keys(item)
            for key, item in reversed(tuple(value.items()))
        }
    if isinstance(value, list):
        return [_reverse_object_keys(item) for item in value]
    return value


def _mutate_valid_document(document: dict[str, object], mutation: str) -> None:
    assets = document["assets"]
    timelines = document["timelines"]
    assert isinstance(assets, list) and isinstance(timelines, list)
    asset = assets[0]
    timeline = timelines[0]
    assert isinstance(asset, dict) and isinstance(timeline, dict)
    streams = asset["streams"]
    tracks = timeline["tracks"]
    links = timeline["av_clip_links"]
    assert isinstance(streams, list) and isinstance(tracks, list)
    assert isinstance(links, list)
    video = streams[0]
    audio = streams[1]
    video_track = tracks[0]
    audio_track = tracks[1]
    link = links[0]
    assert isinstance(video, dict) and isinstance(audio, dict)
    assert isinstance(video_track, dict) and isinstance(audio_track, dict)
    assert isinstance(link, dict)
    video_clip = video_track["items"][0]
    audio_clip = audio_track["items"][0]
    assert isinstance(video_clip, dict) and isinstance(audio_clip, dict)

    if mutation == "project_id":
        document["id"] = "project-changed"
    elif mutation == "project_name":
        document["name"] = "Changed project"
    elif mutation == "project_metadata":
        document["metadata"] = {"movix.note": "changed"}
    elif mutation == "asset_id":
        asset["id"] = "asset-changed"
        video_clip["asset_id"] = "asset-changed"
        audio_clip["asset_id"] = "asset-changed"
    elif mutation == "asset_name":
        asset["name"] = "Changed asset"
    elif mutation == "asset_uri":
        asset["uri"] = "media/changed.mp4"
    elif mutation == "asset_metadata":
        asset["metadata"] = {"movix.note": 1}
    elif mutation == "video_stream_id":
        video["id"] = "video-changed"
        video_clip["stream_id"] = "video-changed"
    elif mutation == "video_duration":
        video["duration"] = {"value": 21, "timescale": 1}
    elif mutation == "stream_offsets":
        video["presentation_offset"] = {"value": 2, "timescale": 1}
        audio["presentation_offset"] = {"value": 1, "timescale": 1}
    elif mutation == "video_rate":
        video["frame_rate"] = {"numerator": 50, "denominator": 1}
    elif mutation == "video_transform":
        video["display_transform"] = {
            "rotation_degrees_cw": 90,
            "mirrored_horizontally": True,
        }
    elif mutation == "video_binding":
        video["binding"] = {
            "type": "container_stream",
            "container_stream_index": 2,
            "kind": "video",
            "format_stream_id": 101,
        }
    elif mutation == "audio_stream_id":
        audio["id"] = "audio-changed"
        audio_clip["stream_id"] = "audio-changed"
    elif mutation == "audio_sample_rate":
        audio["sample_rate"] = 44_100
    elif mutation == "timeline_id":
        timeline["id"] = "timeline-changed"
        document["main_timeline_id"] = "timeline-changed"
    elif mutation == "timeline_name":
        timeline["name"] = "Changed Timeline"
    elif mutation == "timeline_rate":
        timeline["edit_rate"] = {"numerator": 50, "denominator": 1}
    elif mutation == "timeline_metadata":
        timeline["metadata"] = {"movix.note": False}
    elif mutation == "video_track_id":
        video_track["id"] = "track-video-changed"
    elif mutation == "video_track_name":
        video_track["name"] = "Video changed"
    elif mutation == "clip_ids":
        video_clip["id"] = "video-clip-changed"
        audio_clip["id"] = "audio-clip-changed"
        link["video_clip_id"] = "video-clip-changed"
        link["audio_clip_id"] = "audio-clip-changed"
    elif mutation == "clip_names":
        video_clip["name"] = "Video clip changed"
        audio_clip["name"] = "Audio clip changed"
    elif mutation == "clip_metadata":
        video_clip["metadata"] = {"movix.note": [1, 2]}
    elif mutation == "link_id":
        link["id"] = "link-changed"
    else:
        raise AssertionError(f"Unknown mutation: {mutation}")
