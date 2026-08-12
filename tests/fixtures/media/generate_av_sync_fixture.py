"""Generate the v0.10 flash/tone fixture and its current v0.4 Project."""

from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
from math import sin, tau
from pathlib import Path
from struct import pack

if __package__:
    from .generate_project_fixtures import build_av_sync_project
else:
    from generate_project_fixtures import build_av_sync_project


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
    build_av_sync_project(media_path).save_json(project_path)


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
    )
    parser.add_argument(
        "--project-only",
        action="store_true",
        help="rebuild only the v0.4 Project JSON without encoding media",
    )
    args = parser.parse_args()
    if args.project_only:
        args.output_directory.mkdir(parents=True, exist_ok=True)
        media_path = args.output_directory / "av_sync_preview.mp4"
        project_path = args.output_directory / "av_sync_preview_project.movix.json"
        _write_project(media_path, project_path)
    else:
        media_path, project_path = generate_fixture(args.output_directory)
        print(f"{_digest(media_path)}  {media_path.name}")
    print(f"{_digest(project_path)}  {project_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
