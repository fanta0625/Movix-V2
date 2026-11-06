"""Per-frame display-matrix evidence without retaining decoded frames.

The probe must keep detecting a stream whose display matrix changes from frame
to frame, and it must reject matrices Core cannot represent.  Reading that
evidence through PyAV's ``Frame.side_data`` property is not acceptable: PyAV
caches a ``SideDataContainer`` on the frame and the container holds the frame
again, so every inspected frame joins a reference cycle that only the cyclic
garbage collector can free.  For 4K material one frame is about 12 MiB, and one
verification scan retained several gigabytes of decoded frames.

These tests pin both halves of the replacement:

* the same raw per-frame evidence is read (matrix appearing late, a changed
  rotation, a changed mirror, a shear or translation matrix), so conflict and
  unsupported-transform rejection are unchanged;
* the read is cycle free (the frame keeps no cached view, and a long decode
  sequence does not accumulate already-consumed frames) without ever calling
  ``gc.collect``.
"""

from __future__ import annotations

from fractions import Fraction
import gc
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("av") is None,
    reason="PyAV is required for the display-matrix evidence tests",
)

from movix.media import CadenceProbeMode, MediaError, _pyav  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_SCALE = 1 << 16


def _matrix(a: int, b: int, c: int, d: int, *, x: int = 0, y: int = 0) -> bytes:
    """One FFmpeg ``AVDisplayMatrix`` payload (nine 32-bit values)."""

    values = (a, b, 0, c, d, 0, x, y, 1 << 30)
    return b"".join(value.to_bytes(4, "little", signed=True) for value in values)


_IDENTITY = _matrix(_SCALE, 0, 0, _SCALE)
_ROTATED_90_CW = _matrix(0, _SCALE, -_SCALE, 0)
_MIRRORED = _matrix(-_SCALE, 0, 0, _SCALE)
_SHEARED = _matrix(_SCALE, _SCALE // 2, 0, _SCALE)
_TRANSLATED = _matrix(_SCALE, 0, 0, _SCALE, x=4 * _SCALE)


class _SideData:
    type = SimpleNamespace(name="DISPLAYMATRIX")

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __bytes__(self) -> bytes:
        return self._payload


class _Frame:
    """Decoded-frame double carrying one optional display matrix."""

    time_base = Fraction(1, 25)

    def __init__(self, pts: int, matrix: bytes | None = None) -> None:
        self.pts = pts
        self.side_data = () if matrix is None else (_SideData(matrix),)


class _Container:
    def __init__(self, frames: list[_Frame]) -> None:
        self._frames = frames
        self.closed = False
        self.streams = (SimpleNamespace(index=0, type="video"),)

    def decode(self, _stream):
        yield from self._frames

    def close(self) -> None:
        self.closed = True


def _header() -> _pyav._StreamHeader:
    return _pyav._StreamHeader(
        container_stream_index=0,
        stream_type="video",
        format_stream_id=0,
        time_base=Fraction(1, 25),
        start_time=None,
        duration=100,
        sample_rate=None,
        coded_width_pixels=1,
        coded_height_pixels=1,
        pixel_aspect_ratio=None,
        average_rate=None,
        base_rate=None,
        guessed_rate=None,
        metadata=(),
        attached_picture=False,
    )


def _probe(monkeypatch: pytest.MonkeyPatch, frames: list[_Frame]):
    container = _Container(frames)
    monkeypatch.setattr(
        _pyav, "_open_input", lambda *_args, **_kwargs: container
    )
    return _pyav._probe_video(
        SimpleNamespace(),
        Path("scanned-media.mp4"),
        _header(),
        CadenceProbeMode.FULL_SCAN,
    )


def test_a_matrix_that_appears_on_a_later_frame_is_still_authoritative(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [_Frame(0), _Frame(1), _Frame(2, _ROTATED_90_CW), _Frame(3)]

    raw, _diagnostics = _probe(monkeypatch, frames)

    assert raw.display_transform.rotation_degrees_cw == 90
    assert raw.display_transform.mirrored_horizontally is False


def test_a_matrix_change_with_the_same_rotation_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [
        _Frame(0, _ROTATED_90_CW),
        _Frame(1, _ROTATED_90_CW),
        _Frame(2, _matrix(0, -_SCALE, _SCALE, 0)),
    ]

    with pytest.raises(MediaError) as raised:
        _probe(monkeypatch, frames)

    assert raised.value.code == "unsupported_display_transform"
    assert "conflicting display matrices" in raised.value.message


def test_a_mirror_change_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [_Frame(0, _IDENTITY), _Frame(1, _MIRRORED)]

    with pytest.raises(MediaError) as raised:
        _probe(monkeypatch, frames)

    assert raised.value.code == "unsupported_display_transform"
    assert "conflicting display matrices" in raised.value.message


def test_a_later_unsupported_matrix_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for unsupported in (_SHEARED, _TRANSLATED):
        frames = [_Frame(0, _IDENTITY), _Frame(1, unsupported)]

        with pytest.raises(MediaError) as raised:
            _probe(monkeypatch, frames)

        assert raised.value.code == "unsupported_display_transform"


def test_an_unsupported_first_matrix_keeps_its_typed_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [_Frame(0, _TRANSLATED), _Frame(1, _TRANSLATED)]

    with pytest.raises(MediaError) as raised:
        _probe(monkeypatch, frames)

    assert raised.value.code == "unsupported_display_transform"
    assert "translation" in raised.value.message


def test_a_stable_matrix_is_accepted_for_the_whole_scan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [_Frame(index, _MIRRORED) for index in range(30)]

    raw, _diagnostics = _probe(monkeypatch, frames)

    assert raw.display_transform.rotation_degrees_cw == 0
    assert raw.display_transform.mirrored_horizontally is True


def test_a_stream_without_a_matrix_reads_no_matrix_at_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [_Frame(index) for index in range(10)]

    raw, _diagnostics = _probe(monkeypatch, frames)

    assert raw.display_transform.rotation_degrees_cw == 0
    assert raw.display_transform.mirrored_horizontally is False


# -- real PyAV access and object lifetime ---------------------------------


def _decode_frames(path: Path, count: int):
    """Yield the first ``count`` decoded frames of one real fixture."""

    import av

    container = av.open(str(path))
    try:
        stream = container.streams.video[0]
        for index, frame in enumerate(container.decode(stream)):
            yield frame
            if index + 1 >= count:
                return
    finally:
        container.close()


def test_the_matrix_view_is_never_cached_on_the_frame() -> None:
    """The view we read must not become part of the frame's own references."""

    frames = _decode_frames(_FIXTURES / "video_rotated.mp4", 1)
    frame = next(frames)
    frames.close()

    view = _pyav._fresh_side_data_view(frame)
    assert view is not None
    payload = [bytes(item) for item in view]
    del view

    assert payload and len(payload[0]) == 36
    referents = {
        type(referent).__name__ for referent in gc.get_referents(frame)
    }
    assert "SideDataContainer" not in referents


def test_real_per_frame_matrix_reading_yields_the_same_transform() -> None:
    matrices = []
    for frame in _decode_frames(_FIXTURES / "video_rotated.mp4", 4):
        matrices.append(_pyav._frame_display_matrix(frame, 0))

    assert matrices
    assert all(matrix == matrices[0] for matrix in matrices)
    transform, _diagnostics = _pyav._display_transform(matrices[0], (), 0)
    assert transform.rotation_degrees_cw == 90


def test_a_long_scan_does_not_retain_already_consumed_frames() -> None:
    """Consumed frames must die by reference counting, not by a GC pass.

    Reading side data through ``Frame.side_data`` leaves one live frame per
    inspected frame (measured: 301 live frames for 300 decoded frames) until a
    generation-2 collection happens to run.  The bounded read keeps only the
    decoder's own working frames, and this census never calls ``gc.collect``.
    """

    import av

    consumed = 0
    for frame in _decode_frames(_FIXTURES / "preview_25fps.mp4", 50):
        _pyav._frame_display_matrix(frame, 0)
        consumed += 1
    assert consumed == 50

    live = sum(1 for item in gc.get_objects() if isinstance(item, av.VideoFrame))
    assert live <= 8, (
        f"{live} decoded frames are still alive after a {consumed} frame scan; "
        "the per-frame side-data read is retaining them"
    )
