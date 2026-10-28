"""Real PyAV Export honours the Clip-owned creative LUT.

Owner: ``movix.export``. The offline backend decodes each layer, calls the one
shared ``movix.media`` compositor and only then encodes, so the creative LUT has
to reach the exported pixels through exactly the same stage the Program Preview
uses. The fixture has three vertical colour bands; the assertions compare band
means instead of re-deriving the compositor formula, so the production
compositor is not its own oracle.
"""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import av
import pytest

from movix.core import ClipCreativeLut, FrameRate, Time
from movix.export import export_with_pyav
from movix.export.errors import ExportPlanError, ExportPlanErrorCode
from movix.export.planning import build_export_plan
from movix.media import LutLibrary, parse_cube_lut
from tests.export.backend_support import make_backend_project, make_backend_request
from tests.export.support import make_export_program
from movix.export.models import ExportPresetId

_DURATION = Time.frames(6, FrameRate(25))
_FIXTURE = "export_bt709_asymmetric.mp4"

IDENTITY_ROWS = (
    "0.0 0.0 0.0",
    "1.0 0.0 0.0",
    "0.0 1.0 0.0",
    "1.0 1.0 0.0",
    "0.0 0.0 1.0",
    "1.0 0.0 1.0",
    "0.0 1.0 1.0",
    "1.0 1.0 1.0",
)
#: out = (b, g, r): swaps the red and blue channels exactly (affine per channel,
#: so trilinear interpolation reproduces it).
SWAP_ROWS = (
    "0.0 0.0 0.0",
    "0.0 0.0 1.0",
    "0.0 1.0 0.0",
    "0.0 1.0 1.0",
    "1.0 0.0 0.0",
    "1.0 0.0 1.0",
    "1.0 1.0 0.0",
    "1.0 1.0 1.0",
)


def _cube(rows) -> bytes:
    return (
        'TITLE "Export LUT"\n'
        "LUT_3D_SIZE 2\n"
        + "\n".join(rows)
        + "\n"
    ).encode("utf-8")


def _library(tmp_path: Path, rows) -> tuple[LutLibrary, ClipCreativeLut]:
    raw = _cube(rows)
    root = tmp_path / "luts"
    root.mkdir(parents=True, exist_ok=True)
    (root / "export.cube").write_bytes(raw)
    reference = ClipCreativeLut(
        lut_id="sha256:" + sha256(raw).hexdigest(),
        name="Export LUT",
        size=2,
        intensity=Fraction(1),
    )
    return LutLibrary([root]), reference


def _export(
    target: Path,
    *,
    lut: ClipCreativeLut | None = None,
    library: LutLibrary | None = None,
) -> Path:
    project, timeline_id = make_backend_project(
        media_name=_FIXTURE,
        audio_index=None,
        duration=_DURATION,
        lut=lut,
    )
    request = make_backend_request(
        project, timeline_id, target, lut_library=library
    )
    return export_with_pyav(request).target_path


def _frame_rgb(path: Path, index: int) -> tuple[bytes, int, int, int]:
    with av.open(str(path)) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[index].reformat(format="rgb24")
    plane = rgb.planes[0]
    return bytes(plane), rgb.width, rgb.height, plane.line_size


def _patch_mean(
    frame: tuple[bytes, int, int, int],
    *,
    left: int,
    right: int,
    top: int,
    bottom: int,
) -> tuple[float, float, float]:
    payload, _width, _height, line_size = frame
    totals = [0.0, 0.0, 0.0]
    count = 0
    for y in range(top, bottom):
        for x in range(left, right):
            offset = y * line_size + x * 3
            for channel in range(3):
                totals[channel] += payload[offset + channel]
            count += 1
    return tuple(total / count for total in totals)  # type: ignore[return-value]


def _bands(frame: tuple[bytes, int, int, int]):
    return (
        _patch_mean(frame, left=886, right=914, top=500, bottom=510),
        _patch_mean(frame, left=940, right=980, top=500, bottom=510),
        _patch_mean(frame, left=1_006, right=1_034, top=500, bottom=510),
    )


def test_identity_lut_export_matches_the_unfiltered_picture(
    tmp_path: Path,
) -> None:
    library, identity = _library(tmp_path, IDENTITY_ROWS)

    plain = _frame_rgb(_export(tmp_path / "plain.mp4"), 5)
    filtered = _frame_rgb(
        _export(tmp_path / "identity.mp4", lut=identity, library=library), 5
    )

    for plain_band, filtered_band in zip(_bands(plain), _bands(filtered)):
        for channel in range(3):
            assert abs(filtered_band[channel] - plain_band[channel]) < 6


def test_channel_swap_lut_reaches_the_exported_pixels(tmp_path: Path) -> None:
    library, swap = _library(tmp_path, SWAP_ROWS)

    plain = _frame_rgb(_export(tmp_path / "plain.mp4"), 5)
    filtered = _frame_rgb(
        _export(tmp_path / "swap.mp4", lut=swap, library=library), 5
    )

    plain_left, plain_middle, plain_right = _bands(plain)
    swapped_left, swapped_middle, swapped_right = _bands(filtered)

    assert plain_left[0] > 150 and plain_left[2] < 90
    assert swapped_left[2] > 150 and swapped_left[0] < 90
    assert plain_right[2] > 90 and plain_right[0] < 90
    assert swapped_right[0] > 90 and swapped_right[2] < 90
    assert abs(swapped_middle[1] - plain_middle[1]) < 20


def test_missing_lut_content_blocks_the_export_plan(tmp_path: Path) -> None:
    library, swap = _library(tmp_path, SWAP_ROWS)
    project, timeline_id = make_backend_project(
        media_name=_FIXTURE,
        audio_index=None,
        duration=_DURATION,
        lut=swap,
    )
    # The library that still holds the applied content is not used here.
    empty = LutLibrary([tmp_path / "empty"])

    with pytest.raises(ExportPlanError) as raised:
        build_export_plan(
            make_export_program(project, timeline_id),
            ExportPresetId.LANDSCAPE_1080P_V0_1,
            lut_library=empty,
        )

    assert raised.value.code is ExportPlanErrorCode.LUT_UNAVAILABLE


def test_a_built_plan_keeps_its_frozen_grid_after_the_file_is_deleted(
    tmp_path: Path,
) -> None:
    """Export freezes the resolved grid at plan build, unlike a live resolution.

    Removing the applied file afterwards must not change a job that already
    resolved it, while a new plan for the same Clip has to block.
    """

    library, swap = _library(tmp_path, SWAP_ROWS)
    project, timeline_id = make_backend_project(
        media_name=_FIXTURE,
        audio_index=None,
        duration=_DURATION,
        lut=swap,
    )
    request = make_backend_request(
        project, timeline_id, tmp_path / "frozen.mp4", lut_library=library
    )
    frozen = request.plan.segments[0].video_layers[0].lut
    assert frozen is not None
    assert frozen.grid.lut_id == swap.lut_id

    (tmp_path / "luts" / "export.cube").unlink()

    # The frozen plan still renders the LUT it resolved when it was built.
    plain = _frame_rgb(_export(tmp_path / "plain.mp4"), 5)
    exported = _frame_rgb(export_with_pyav(request).target_path, 5)
    plain_left = _bands(plain)[0]
    frozen_left = _bands(exported)[0]
    assert plain_left[0] > 150 and plain_left[2] < 90
    assert frozen_left[2] > 150 and frozen_left[0] < 90

    # A plan built now has no content to freeze and must block.
    with pytest.raises(ExportPlanError) as raised:
        build_export_plan(
            make_export_program(project, timeline_id),
            ExportPresetId.LANDSCAPE_1080P_V0_1,
            lut_library=library,
        )
    assert raised.value.code is ExportPlanErrorCode.LUT_UNAVAILABLE


def test_zero_intensity_needs_no_lut_content(tmp_path: Path) -> None:
    library, swap = _library(tmp_path, SWAP_ROWS)
    zero = swap.with_intensity(Fraction(0))
    project, timeline_id = make_backend_project(
        media_name=_FIXTURE,
        audio_index=None,
        duration=_DURATION,
        lut=zero,
    )

    plan = build_export_plan(
        make_export_program(project, timeline_id),
        ExportPresetId.LANDSCAPE_1080P_V0_1,
        lut_library=LutLibrary([tmp_path / "empty"]),
    )

    assert plan.segments[0].video_layers[0].lut is None
    assert plan.segments[0].video_layers[0].color.is_neutral
