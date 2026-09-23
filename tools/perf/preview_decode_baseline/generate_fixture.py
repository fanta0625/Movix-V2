"""Generate the private 1080p Long-GOP Preview performance fixture."""

from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
from pathlib import Path

import av


ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[2]
DEFAULT_OUTPUT = (
    REPO_ROOT
    / "tests"
    / ".tmp"
    / "preview-decode-baseline"
    / "fixture"
    / "preview_1080p25_long_gop.mp4"
)
WIDTH = 1_920
HEIGHT = 1_080
FRAME_RATE = 25
DURATION_SECONDS = 6
GOP_SIZE = 50


def _allowed_output(path: Path) -> Path:
    resolved = path.resolve()
    allowed_roots = (
        (REPO_ROOT / "tests" / ".tmp").resolve(),
        (ROOT / "artifacts").resolve(),
    )
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise ValueError(
            "Fixture output must stay under tests/.tmp or the tool artifacts "
            "directory"
        )
    return resolved


def _fill_frame(frame: av.VideoFrame, index: int) -> None:
    values = (
        32 + (index * 3) % 180,
        64 + (index * 5) % 128,
        192 - (index * 7) % 128,
    )
    for plane, value in zip(frame.planes, values, strict=True):
        plane.update(bytes((value,)) * plane.buffer_size)


def generate_fixture(output: Path) -> dict[str, object]:
    output = _allowed_output(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()

    container = av.open(str(output), mode="w")
    stream = container.add_stream("libx264", rate=FRAME_RATE)
    stream.width = WIDTH
    stream.height = HEIGHT
    stream.pix_fmt = "yuv420p"
    stream.codec_context.gop_size = GOP_SIZE
    stream.codec_context.max_b_frames = 2
    stream.options = {
        "preset": "veryfast",
        "crf": "23",
        "keyint": str(GOP_SIZE),
        "min-keyint": str(GOP_SIZE),
        "scenecut": "0",
    }
    time_base = Fraction(1, FRAME_RATE)
    frame_count = FRAME_RATE * DURATION_SECONDS
    try:
        for index in range(frame_count):
            frame = av.VideoFrame(WIDTH, HEIGHT, "yuv420p")
            frame.pts = index
            frame.time_base = time_base
            _fill_frame(frame, index)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    finally:
        container.close()

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    return {
        "path": output.relative_to(REPO_ROOT).as_posix(),
        "sha256": digest,
        "bytes": output.stat().st_size,
        "width": WIDTH,
        "height": HEIGHT,
        "frame_rate": f"{FRAME_RATE}/1",
        "duration_seconds": DURATION_SECONDS,
        "frame_count": frame_count,
        "codec": "libx264",
        "gop_size": GOP_SIZE,
        "max_b_frames": 2,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = generate_fixture(args.output)
    for key, value in result.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
