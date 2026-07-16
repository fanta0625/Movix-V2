"""Generate the v0.10 flash/tone fixture and its bound linked A/V Project."""

from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
from math import sin, tau
from pathlib import Path
from struct import pack

from movix.core import AudioStream, FrameRate, Project, Time, TimeRange, TrackKind, VideoStream
from movix.media import CadenceProbeMode, import_probed_asset, probe_local_media


WIDTH = 160
HEIGHT = 96
VIDEO_RATE = 25
AUDIO_RATE = 48_000
DURATION_SECONDS = 32
AUDIO_FRAME_SAMPLES = 1_024
DEFAULT_OUTPUT_DIRECTORY = Path(__file__).parent


def generate_fixture(output_directory: Path) -> tuple[Path, Path]:
    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            'PyAV is required. Run: python -m pip install -e ".[media]"'
        ) from error

    output_directory.mkdir(parents=True, exist_ok=True)
    media_path = output_directory / "av_sync_preview.mp4"
    project_path = output_directory / "av_sync_preview_project.movix.json"
    _write_media(av, media_path)
    _write_project(media_path, project_path)
    return media_path, project_path


def _write_media(av: object, path: Path) -> None:
    with av.open(str(path), mode="w", format="mp4") as container:
        video = container.add_stream("mpeg4", rate=VIDEO_RATE)
        video.width = WIDTH
        video.height = HEIGHT
        video.pix_fmt = "yuv420p"
        video.bit_rate = 300_000
        video.gop_size = VIDEO_RATE
        video.time_base = Fraction(1, VIDEO_RATE)
        video.codec_context.time_base = Fraction(1, VIDEO_RATE)
        video.codec_context.color_primaries = 1
        video.codec_context.color_trc = 1
        video.codec_context.colorspace = 1
        video.codec_context.color_range = 1
        video.metadata["title"] = "flash-25fps"

        audio = container.add_stream("aac", rate=AUDIO_RATE)
        audio.layout = "mono"
        audio.bit_rate = 96_000
        audio.metadata["title"] = "tone-marker-48k"

        video_index = 0
        audio_index = 0
        video_count = VIDEO_RATE * DURATION_SECONDS
        audio_count = AUDIO_RATE * DURATION_SECONDS // AUDIO_FRAME_SAMPLES
        while video_index < video_count or audio_index < audio_count:
            video_time = Fraction(video_index, VIDEO_RATE)
            audio_time = Fraction(audio_index * AUDIO_FRAME_SAMPLES, AUDIO_RATE)
            if video_index < video_count and (
                audio_index >= audio_count or video_time <= audio_time
            ):
                frame = _video_frame(av, video_index)
                for packet in video.encode(frame):
                    container.mux(packet)
                video_index += 1
            else:
                frame = _audio_frame(av, audio_index * AUDIO_FRAME_SAMPLES)
                for packet in audio.encode(frame):
                    container.mux(packet)
                audio_index += 1

        for stream in (video, audio):
            for packet in stream.encode():
                container.mux(packet)


def _video_frame(av: object, frame_index: int) -> object:
    frame = av.VideoFrame(WIDTH, HEIGHT, "rgb24")
    within_second = frame_index % VIDEO_RATE
    if within_second == 0:
        color = (255, 255, 255)
    elif within_second == 1:
        color = (96, 96, 96)
    elif frame_index < 10 * VIDEO_RATE:
        color = (20, 40, 120)
    elif frame_index < 20 * VIDEO_RATE:
        color = (20, 120, 40)
    else:
        color = (120, 40, 20)
    row = bytes(color) * WIDTH
    plane = frame.planes[0]
    padding = bytes(plane.line_size - WIDTH * 3)
    plane.update(b"".join(row + padding for _ in range(HEIGHT)))
    frame.pts = frame_index
    frame.time_base = Fraction(1, VIDEO_RATE)
    frame.color_primaries = 1
    frame.color_trc = 1
    frame.colorspace = 1
    frame.color_range = 1
    return frame


def _audio_frame(av: object, start_sample: int) -> object:
    frame = av.AudioFrame(
        format="fltp",
        layout="mono",
        samples=AUDIO_FRAME_SAMPLES,
    )
    values = []
    for offset in range(AUDIO_FRAME_SAMPLES):
        sample = start_sample + offset
        within_second = sample % AUDIO_RATE
        if within_second < AUDIO_RATE // 25:
            values.append(0.25 * sin(tau * 1_000 * sample / AUDIO_RATE))
        else:
            values.append(0.0)
    frame.planes[0].update(pack(f"<{AUDIO_FRAME_SAMPLES}f", *values))
    frame.sample_rate = AUDIO_RATE
    frame.pts = start_sample
    frame.time_base = Fraction(1, AUDIO_RATE)
    return frame


def _write_project(media_path: Path, project_path: Path) -> None:
    probe = probe_local_media(
        media_path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project = Project.create(name="v0.10 A/V sync preview", project_id="sync-project")
    asset = import_probed_asset(
        project,
        probe,
        asset_id="sync-asset",
        name="Flash and tone markers",
        uri=media_path.name,
    )
    video = next(stream for stream in asset.streams if isinstance(stream, VideoStream))
    audio = next(stream for stream in asset.streams if isinstance(stream, AudioStream))
    timeline = project.create_timeline(
        timeline_id="sync-timeline",
        name="Hard cut and gap",
        edit_rate=FrameRate(VIDEO_RATE),
    )
    project.set_main_timeline(timeline.id)
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(track_id="v1", name="V1", kind=TrackKind.VIDEO)
    audio_track = editor.add_track(track_id="a1", name="A1", kind=TrackKind.AUDIO)
    segments = (
        ("a", Time.zero(), Time.zero(), Time.seconds(10)),
        ("b", Time(262, 25), Time.seconds(10), Time.seconds(10)),
        ("c", Time(512, 25), Time.seconds(22), Time(238, 25)),
    )
    for suffix, at, source_start, duration in segments:
        editor.insert_linked_av_clips(
            video_track_id=video_track.id,
            audio_track_id=audio_track.id,
            asset_id=asset.id,
            video_stream_id=video.id,
            audio_stream_id=audio.id,
            at=at,
            asset_source_range=TimeRange(source_start, duration),
            video_clip_id=f"video-{suffix}",
            audio_clip_id=f"audio-{suffix}",
            link_id=f"link-{suffix}",
        )
    project.save_json(project_path)


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
    )
    args = parser.parse_args()
    media_path, project_path = generate_fixture(args.output_directory)
    print(f"{_digest(media_path)}  {media_path.name}")
    print(f"{_digest(project_path)}  {project_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
