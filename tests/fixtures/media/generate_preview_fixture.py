from __future__ import annotations

import argparse
import hashlib
from fractions import Fraction
from pathlib import Path


WIDTH = 160
HEIGHT = 96
FRAME_RATE = 25
FRAME_COUNT = 50
DEFAULT_OUTPUT = Path(__file__).with_name("preview_25fps.mp4")

_DIGITS = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
}


def generate_fixture(path: Path, *, video_stream_count: int = 1) -> None:
    """Generate a 2-second 25fps CFR MP4 with visible frame numbers."""
    if video_stream_count < 1:
        raise ValueError("video_stream_count must be at least one")
    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            "PyAV is required. Run: python -m pip install -e "
            '".[desktop-preview]"'
        ) from error

    path.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(path), mode="w", format="mp4") as container:
        streams = []
        for _ in range(video_stream_count):
            stream = container.add_stream("mpeg4", rate=FRAME_RATE)
            stream.width = WIDTH
            stream.height = HEIGHT
            stream.pix_fmt = "yuv420p"
            stream.bit_rate = 250_000
            stream.gop_size = 1
            streams.append(stream)

        for frame_index in range(FRAME_COUNT):
            rgb = _make_rgb_frame(frame_index)
            for stream in streams:
                frame = av.VideoFrame(WIDTH, HEIGHT, "rgb24")
                _update_rgb_plane(frame.planes[0], rgb)
                frame.pts = frame_index
                frame.time_base = Fraction(1, FRAME_RATE)
                for packet in stream.encode(frame):
                    container.mux(packet)

        for stream in streams:
            for packet in stream.encode():
                container.mux(packet)


def _make_rgb_frame(frame_index: int) -> bytes:
    pixels = bytearray(WIDTH * HEIGHT * 3)
    red = (frame_index * 47) % 256
    green = (frame_index * 83) % 256
    blue = (frame_index * 131) % 256
    for y in range(HEIGHT):
        for x in range(WIDTH):
            offset = (y * WIDTH + x) * 3
            if x < WIDTH // 3:
                color = (red, 32 + y, 32)
            elif x < 2 * WIDTH // 3:
                color = (32, green, 32 + y)
            else:
                color = (32 + y, 32, blue)
            pixels[offset : offset + 3] = bytes(component % 256 for component in color)

    label = f"{frame_index:02d}"
    _draw_digits(pixels, label, x=28, y=20, scale=10, color=(255, 255, 255))
    _draw_progress_bar(pixels, frame_index)
    return bytes(pixels)


def _draw_digits(
    pixels: bytearray,
    text: str,
    *,
    x: int,
    y: int,
    scale: int,
    color: tuple[int, int, int],
) -> None:
    cursor = x
    for character in text:
        glyph = _DIGITS[character]
        for row, bits in enumerate(glyph):
            for column, bit in enumerate(bits):
                if bit == "1":
                    _fill_rect(
                        pixels,
                        cursor + column * scale,
                        y + row * scale,
                        scale,
                        scale,
                        color,
                    )
        cursor += 4 * scale


def _draw_progress_bar(pixels: bytearray, frame_index: int) -> None:
    _fill_rect(pixels, 8, HEIGHT - 12, WIDTH - 16, 4, (16, 16, 16))
    progress = (WIDTH - 16) * (frame_index + 1) // FRAME_COUNT
    _fill_rect(pixels, 8, HEIGHT - 12, progress, 4, (255, 224, 64))


def _fill_rect(
    pixels: bytearray,
    x: int,
    y: int,
    width: int,
    height: int,
    color: tuple[int, int, int],
) -> None:
    for row in range(max(0, y), min(HEIGHT, y + height)):
        for column in range(max(0, x), min(WIDTH, x + width)):
            offset = (row * WIDTH + column) * 3
            pixels[offset : offset + 3] = bytes(color)


def _update_rgb_plane(plane: object, packed_rgb: bytes) -> None:
    buffer = bytearray(plane.buffer_size)
    row_bytes = WIDTH * 3
    for row in range(HEIGHT):
        source_start = row * row_bytes
        target_start = row * plane.line_size
        buffer[target_start : target_start + row_bytes] = packed_rgb[
            source_start : source_start + row_bytes
        ]
    plane.update(buffer)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--video-streams", type=int, default=1)
    args = parser.parse_args()
    generate_fixture(args.output, video_stream_count=args.video_streams)
    print(f"generated: {args.output}")
    print(f"sha256: {sha256(args.output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
