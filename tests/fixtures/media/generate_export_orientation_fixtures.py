"""Generate the CC0 BT.709 orientation fixtures for mirror export evidence.

Two tiny fixtures share one horizontally asymmetric picture (three vertical
colour bands, a left-anchored frame number and a left-to-right progress bar) and
declare SDR BT.709 limited metadata so the offline export color admission accepts
them without an explicit project interpretation:

* ``export_bt709_asymmetric.mp4`` — plain raster, no display matrix;
* ``export_bt709_asymmetric_rotated.mp4`` — same raster with a clockwise 90°
  display matrix, so a Clip mirror can be verified on a source that already
  rotates.

The picture asymmetry is what makes a horizontal mirror observable in exported
pixels; a solid-colour frame would hide it.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

try:  # package import during tests
    from .generate_preview_fixture import _make_rgb_frame
except ImportError:  # direct script execution
    from generate_preview_fixture import _make_rgb_frame

WIDTH = 160
HEIGHT = 96
FRAME_RATE = 25
FRAME_COUNT = 6
DEFAULT_OUTPUT_DIRECTORY = Path(__file__).parent

PLAIN_NAME = "export_bt709_asymmetric.mp4"
ROTATED_NAME = "export_bt709_asymmetric_rotated.mp4"


def generate_fixtures(output_directory: Path) -> tuple[Path, Path]:
    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            "PyAV is required. Run: python -m pip install -e '.[media]'"
        ) from error

    output_directory.mkdir(parents=True, exist_ok=True)
    plain = output_directory / PLAIN_NAME
    rotated = output_directory / ROTATED_NAME
    _write(av, plain, rotation_degrees_cw=0)
    _write(av, rotated, rotation_degrees_cw=90)
    return plain, rotated


def _write(av: object, path: Path, *, rotation_degrees_cw: int) -> None:
    with av.open(
        str(path), mode="w", format="mp4", options={"movflags": "+faststart"}
    ) as container:
        stream = container.add_stream("mpeg4", rate=FRAME_RATE)
        stream.width = WIDTH
        stream.height = HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = 250_000
        stream.gop_size = 1
        stream.time_base = Fraction(1, FRAME_RATE)
        stream.codec_context.time_base = stream.time_base
        stream.codec_context.color_primaries = 1
        stream.codec_context.color_trc = 1
        stream.codec_context.colorspace = 1
        stream.codec_context.color_range = 1
        if rotation_degrees_cw:
            stream.set_display_rotation(-rotation_degrees_cw)
        for frame_index in range(FRAME_COUNT):
            frame = av.VideoFrame(WIDTH, HEIGHT, "rgb24")
            plane = frame.planes[0]
            rgb = _make_rgb_frame(frame_index)
            row_bytes = WIDTH * 3
            padding = bytes(plane.line_size - row_bytes)
            plane.update(
                b"".join(
                    rgb[row * row_bytes : (row + 1) * row_bytes] + padding
                    for row in range(HEIGHT)
                )
            )
            frame.pts = frame_index
            frame.time_base = Fraction(1, FRAME_RATE)
            frame.color_primaries = 1
            frame.color_trc = 1
            frame.colorspace = 1
            frame.color_range = 1
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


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
    except ModuleNotFoundError as error:  # pragma: no cover - CLI guard
        raise SystemExit(
            "PyAV is required. Run: python -m pip install -e '.[media]'"
        ) from error
    paths = generate_fixtures(args.output_directory)
    print(f"PyAV: {av.__version__}")
    print(f"FFmpeg libraries: {av.library_versions}")
    for path in paths:
        print(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
