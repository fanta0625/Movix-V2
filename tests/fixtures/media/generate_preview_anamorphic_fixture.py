"""Generate the real anamorphic (non-square source PAR) Preview/Export fixture.

The fixture is a 2-second 25 fps CFR MP4 with a 160x96 coded raster and an
explicit 2:1 sample aspect ratio (display extent 320x96).  Three vertical color
bands make the anamorphic stretch, the fit/letterbox and the quarter-turn
display axis observable when the frame is composed onto a Program canvas.

Regenerate with:

    python tests/fixtures/media/generate_preview_anamorphic_fixture.py
"""

from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path


WIDTH = 160
HEIGHT = 96
PIXEL_ASPECT_RATIO = Fraction(2, 1)
FRAME_RATE = Fraction(25, 1)
FRAME_COUNT = 50
DEFAULT_OUTPUT = Path(__file__).with_name("preview_anamorphic_2to1.mp4")

LEFT_BAND = (255, 0, 0)
MIDDLE_BAND = (0, 255, 0)
RIGHT_BAND = (0, 0, 255)


def generate_fixture(path: Path = DEFAULT_OUTPUT) -> Path:
    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            'PyAV is required. Run: python -m pip install -e ".[desktop-preview]"'
        ) from error

    path.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(path), mode="w", format="mp4") as container:
        stream = container.add_stream("mpeg4", rate=FRAME_RATE)
        stream.width = WIDTH
        stream.height = HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = 250_000
        stream.gop_size = 1
        stream.codec_context.sample_aspect_ratio = PIXEL_ASPECT_RATIO
        stream.codec_context.color_primaries = 1
        stream.codec_context.color_trc = 1
        stream.codec_context.colorspace = 1
        stream.codec_context.color_range = 1
        for frame_index in range(FRAME_COUNT):
            frame = av.VideoFrame(WIDTH, HEIGHT, "rgb24")
            _update_rgb_plane(frame.planes[0], _band_frame())
            frame.pts = frame_index
            frame.time_base = Fraction(1, 1) / FRAME_RATE
            frame.color_primaries = 1
            frame.color_trc = 1
            frame.colorspace = 1
            frame.color_range = 1
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    return path


def _band_frame() -> bytes:
    pixels = bytearray(WIDTH * HEIGHT * 3)
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if x < WIDTH // 3:
                color = LEFT_BAND
            elif x < 2 * WIDTH // 3:
                color = MIDDLE_BAND
            else:
                color = RIGHT_BAND
            offset = (y * WIDTH + x) * 3
            pixels[offset : offset + 3] = bytes(color)
    return bytes(pixels)


def _update_rgb_plane(plane: object, rgb: bytes) -> None:
    row_bytes = WIDTH * 3
    padding = bytes(plane.line_size - row_bytes)
    plane.update(
        b"".join(
            rgb[y * row_bytes : (y + 1) * row_bytes] + padding
            for y in range(HEIGHT)
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="output MP4 path",
    )
    arguments = parser.parse_args()
    print(generate_fixture(arguments.output))


if __name__ == "__main__":
    main()
