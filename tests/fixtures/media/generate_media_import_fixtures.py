from __future__ import annotations

import argparse
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from struct import pack

try:
    from .generate_preview_fixture import _make_rgb_frame, _update_rgb_plane, sha256
except ImportError:  # direct script execution places this directory on sys.path
    from generate_preview_fixture import _make_rgb_frame, _update_rgb_plane, sha256


WIDTH = 160
HEIGHT = 96
DEFAULT_OUTPUT_DIRECTORY = Path(__file__).parent
AUDIO_FRAME_SAMPLES = 1024


@dataclass(frozen=True, slots=True)
class VideoSpec:
    title: str
    rate: Fraction
    time_base: Fraction
    pts: tuple[int, ...]
    marker_offset: int
    rotation_degrees_cw: int = 0
    codec: str = "mpeg4"


@dataclass(frozen=True, slots=True)
class AudioSpec:
    title: str
    sample_rate: int
    start_sample: int
    frame_count: int
    marker_period: int


StreamSpec = VideoSpec | AudioSpec


FIXTURE_SPECS: dict[str, tuple[StreamSpec, ...]] = {
    "av_cfr_offset.mp4": (
        VideoSpec(
            title="cfr-30000-1001",
            rate=Fraction(30_000, 1_001),
            time_base=Fraction(1_001, 30_000),
            pts=tuple(range(30)),
            marker_offset=0,
        ),
        AudioSpec(
            title="mono-48k-offset-1-4s",
            sample_rate=48_000,
            # The bundled AAC encoder contributes 1056 samples of priming in
            # this MP4 path. Offset input PTS so the decoded/header start is
            # exactly 12000 / 48000 == 1/4 second.
            start_sample=13_056,
            frame_count=32,
            marker_period=48,
        ),
    ),
    "av_multistream.mp4": (
        VideoSpec(
            title="video-a",
            rate=Fraction(25, 1),
            time_base=Fraction(1, 25),
            pts=tuple(range(12)),
            marker_offset=0,
        ),
        AudioSpec(
            title="audio-a-48k",
            sample_rate=48_000,
            start_sample=0,
            frame_count=20,
            marker_period=40,
        ),
        VideoSpec(
            title="video-b",
            rate=Fraction(25, 1),
            time_base=Fraction(1, 25),
            pts=tuple(range(12)),
            marker_offset=60,
        ),
        AudioSpec(
            title="audio-b-44k1",
            sample_rate=44_100,
            start_sample=0,
            frame_count=20,
            marker_period=63,
        ),
    ),
    "video_only.mp4": (
        VideoSpec(
            title="video-only",
            rate=Fraction(25, 1),
            time_base=Fraction(1, 25),
            pts=tuple(range(10)),
            marker_offset=20,
        ),
    ),
    "video_vfr.mp4": (
        VideoSpec(
            title="vfr-deltas-1-2-3-4-5",
            rate=Fraction(30, 1),
            time_base=Fraction(1, 30),
            pts=(0, 1, 3, 6, 10, 15),
            marker_offset=40,
        ),
    ),
    "video_rotated.mp4": (
        VideoSpec(
            title="display-matrix-90-cw",
            rate=Fraction(25, 1),
            time_base=Fraction(1, 25),
            pts=tuple(range(6)),
            marker_offset=80,
            rotation_degrees_cw=90,
        ),
    ),
    # H.264 carries no VUI sample aspect ratio here, so AVFormat leaves the
    # stream sample aspect ratio unspecified (PyAV reports None).  This fixture
    # reproduces the ordinary producer case that must still import.
    "video_missing_sar.mp4": (
        VideoSpec(
            title="h264-no-sample-aspect-ratio",
            rate=Fraction(25, 1),
            time_base=Fraction(1, 25),
            pts=tuple(range(8)),
            marker_offset=100,
            codec="h264",
        ),
    ),
}


def generate_fixtures(output_directory: Path) -> tuple[Path, ...]:
    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            "PyAV is required. Run: python -m pip install -e \".[media]\""
        ) from error

    output_directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, specs in FIXTURE_SPECS.items():
        path = output_directory / filename
        _generate_fixture(av, path, specs)
        paths.append(path)
    return tuple(paths)


def _generate_fixture(av: object, path: Path, specs: tuple[StreamSpec, ...]) -> None:
    with av.open(str(path), mode="w", format="mp4") as container:
        streams = []
        events = []
        for order, spec in enumerate(specs):
            if isinstance(spec, VideoSpec):
                stream = container.add_stream(spec.codec, rate=spec.rate)
                stream.width = WIDTH
                stream.height = HEIGHT
                stream.pix_fmt = "yuv420p"
                stream.bit_rate = 200_000
                stream.gop_size = 1
                stream.time_base = spec.time_base
                stream.codec_context.time_base = spec.time_base
                stream.metadata["title"] = spec.title
                if spec.rotation_degrees_cw:
                    stream.set_display_rotation(-spec.rotation_degrees_cw)
                for frame_index, pts in enumerate(spec.pts):
                    frame = _video_frame(
                        av,
                        spec.marker_offset + frame_index,
                        pts=pts,
                        time_base=spec.time_base,
                    )
                    events.append((Fraction(pts) * spec.time_base, order, stream, frame))
            else:
                stream = container.add_stream("aac", rate=spec.sample_rate)
                stream.layout = "mono"
                stream.bit_rate = 64_000
                stream.metadata["title"] = spec.title
                time_base = Fraction(1, spec.sample_rate)
                for frame_index in range(spec.frame_count):
                    pts = spec.start_sample + frame_index * AUDIO_FRAME_SAMPLES
                    frame = _audio_frame(
                        av,
                        sample_rate=spec.sample_rate,
                        pts=pts,
                        marker_period=spec.marker_period,
                    )
                    events.append((Fraction(pts) * time_base, order, stream, frame))
            streams.append(stream)

        for _, _, stream, frame in sorted(events, key=lambda event: event[:2]):
            for packet in stream.encode(frame):
                container.mux(packet)
        for stream in streams:
            for packet in stream.encode():
                container.mux(packet)


def _video_frame(
    av: object,
    marker: int,
    *,
    pts: int,
    time_base: Fraction,
) -> object:
    frame = av.VideoFrame(WIDTH, HEIGHT, "rgb24")
    _update_rgb_plane(frame.planes[0], _make_rgb_frame(marker))
    frame.pts = pts
    frame.time_base = time_base
    return frame


def _audio_frame(
    av: object,
    *,
    sample_rate: int,
    pts: int,
    marker_period: int,
) -> object:
    frame = av.AudioFrame(
        format="fltp",
        layout="mono",
        samples=AUDIO_FRAME_SAMPLES,
    )
    values = []
    half_period = max(1, marker_period // 2)
    for offset in range(AUDIO_FRAME_SAMPLES):
        phase = ((pts + offset) // half_period) % 2
        values.append(0.20 if phase == 0 else -0.20)
    frame.planes[0].update(pack(f"<{AUDIO_FRAME_SAMPLES}f", *values))
    frame.sample_rate = sample_rate
    frame.pts = pts
    frame.time_base = Fraction(1, sample_rate)
    return frame


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
    )
    args = parser.parse_args()

    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            "PyAV is required. Run: python -m pip install -e \".[media]\""
        ) from error

    paths = generate_fixtures(args.output_directory)
    print(f"PyAV: {av.__version__}")
    print(f"FFmpeg libraries: {av.library_versions}")
    for path in paths:
        print(f"{sha256(path)}  {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
