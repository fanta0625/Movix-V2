"""Generate the CC0 v0.11.2 BT.709 export input fixtures."""

from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
from math import sin, tau
from pathlib import Path
from struct import pack


WIDTH = 160
HEIGHT = 96
DURATION_SECONDS = 4
DEFAULT_OUTPUT_DIRECTORY = Path(__file__).parent


def generate_fixtures(output_directory: Path) -> tuple[Path, Path, Path]:
    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            'PyAV is required. Run: python -m pip install -e ".[media]"'
        ) from error
    output_directory.mkdir(parents=True, exist_ok=True)
    multi = output_directory / "export_bt709_multistream.mp4"
    vfr = output_directory / "export_bt709_vfr.mp4"
    unspecified_hd = output_directory / "export_unspecified_hd_720p.mp4"
    _write_multistream(av, multi)
    _write_vfr(av, vfr)
    _write_unspecified_hd(av, unspecified_hd)
    return multi, vfr, unspecified_hd


def _write_multistream(av: object, path: Path) -> None:
    with av.open(str(path), mode="w", format="mp4", options={"movflags": "+faststart"}) as container:
        video25 = _add_video(container, "mpeg4", Fraction(25), "video-25")
        video50 = _add_video(container, "mpeg4", Fraction(50), "video-50")
        audio44 = _add_audio(container, 44_100, "audio-44100")
        audio48 = _add_audio(container, 48_000, "audio-48000")
        counts = {video25: 25 * DURATION_SECONDS, video50: 50 * DURATION_SECONDS}
        indexes = {video25: 0, video50: 0, audio44: 0, audio48: 0}
        audio_totals = {audio44: 44_100 * DURATION_SECONDS, audio48: 48_000 * DURATION_SECONDS}
        streams = (video25, video50, audio44, audio48)
        while True:
            active = []
            for stream in streams:
                index = indexes[stream]
                if stream.type == "video" and index < counts[stream]:
                    active.append((Fraction(index, int(stream.average_rate)), stream))
                elif stream.type == "audio" and index < audio_totals[stream]:
                    active.append((Fraction(index, stream.codec_context.sample_rate), stream))
            if not active:
                break
            _, stream = min(active, key=lambda value: (value[0], value[1].index))
            index = indexes[stream]
            if stream.type == "video":
                frame = _video_frame(av, index, int(stream.average_rate), stream.index)
                indexes[stream] += 1
            else:
                total = audio_totals[stream]
                samples = min(1_024, total - index)
                frame = _audio_frame(av, index, samples, stream.codec_context.sample_rate)
                indexes[stream] += samples
            for packet in stream.encode(frame):
                container.mux(packet)
        for stream in streams:
            for packet in stream.encode():
                container.mux(packet)


def _write_vfr(av: object, path: Path) -> None:
    time_base = Fraction(1, 1_000)
    pts_values = (0, 40, 80, 160, 200, 240, 360, 400, 480, 600, 640, 800, 920)
    with av.open(str(path), mode="w", format="mp4", options={"movflags": "+faststart"}) as container:
        stream = _add_video(container, "mpeg4", Fraction(25), "video-vfr")
        stream.time_base = time_base
        stream.codec_context.time_base = time_base
        for index, pts in enumerate(pts_values):
            frame = _video_frame(av, index, 25, 2)
            frame.pts = pts
            frame.time_base = time_base
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def _write_unspecified_hd(av: object, path: Path) -> None:
    rate = Fraction(25)
    with av.open(
        str(path),
        mode="w",
        format="mp4",
        options={"movflags": "+faststart"},
    ) as container:
        stream = container.add_stream("mpeg4", rate=rate)
        stream.width = 1_280
        stream.height = 720
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = 250_000
        stream.gop_size = 25
        stream.time_base = Fraction(1, 25)
        stream.codec_context.time_base = stream.time_base
        stream.metadata["title"] = "unspecified-hd-720p"
        for index in range(2):
            frame = av.VideoFrame(1_280, 720, "rgb24")
            color = (32, 96, 192) if index == 0 else (192, 96, 32)
            row = bytes(color) * frame.width
            plane = frame.planes[0]
            padding = bytes(plane.line_size - frame.width * 3)
            plane.update(b"".join(row + padding for _ in range(frame.height)))
            frame.pts = index
            frame.time_base = Fraction(1, 25)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def _add_video(container: object, codec: str, rate: Fraction, title: str) -> object:
    stream = container.add_stream(codec, rate=rate)
    stream.width = WIDTH
    stream.height = HEIGHT
    stream.pix_fmt = "yuv420p"
    stream.bit_rate = 250_000
    stream.gop_size = int(rate)
    stream.time_base = Fraction(rate.denominator, rate.numerator)
    stream.codec_context.time_base = stream.time_base
    stream.codec_context.color_primaries = 1
    stream.codec_context.color_trc = 1
    stream.codec_context.colorspace = 1
    stream.codec_context.color_range = 1
    stream.metadata["title"] = title
    return stream


def _add_audio(container: object, rate: int, title: str) -> object:
    stream = container.add_stream("aac", rate=rate)
    stream.layout = "stereo"
    stream.bit_rate = 96_000
    stream.codec_context.profile = "LC"
    stream.metadata["title"] = title
    return stream


def _video_frame(av: object, frame_index: int, rate: int, stream_index: int) -> object:
    frame = av.VideoFrame(WIDTH, HEIGHT, "rgb24")
    if frame_index % rate == 0:
        color = (235, 235, 235)
    elif stream_index == 0:
        color = ((frame_index * 9) % 220 + 16, 50, 130)
    elif stream_index == 1:
        color = (40, (frame_index * 7) % 220 + 16, 80)
    else:
        color = (60, 80, (frame_index * 13) % 220 + 16)
    row = bytes(color) * WIDTH
    plane = frame.planes[0]
    padding = bytes(plane.line_size - WIDTH * 3)
    plane.update(b"".join(row + padding for _ in range(HEIGHT)))
    frame.pts = frame_index
    frame.time_base = Fraction(1, rate)
    frame.color_primaries = 1
    frame.color_trc = 1
    frame.colorspace = 1
    frame.color_range = 1
    return frame


def _audio_frame(av: object, start: int, samples: int, rate: int) -> object:
    frame = av.AudioFrame(format="fltp", layout="stereo", samples=samples)
    values = []
    for offset in range(samples):
        sample = start + offset
        marker = sample % rate < rate // 25
        values.append(0.2 * sin(tau * 660 * sample / rate) if marker else 0.0)
    payload = pack(f"<{samples}f", *values)
    frame.planes[0].update(payload)
    frame.planes[1].update(payload)
    frame.sample_rate = rate
    frame.pts = start
    frame.time_base = Fraction(1, rate)
    return frame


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
    for path in generate_fixtures(args.output_directory):
        print(f"{_digest(path)}  {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
