from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from movix.media import CadenceProbeMode
from movix.media import _pyav


class _Frame:
    time_base = Fraction(1, 25)
    side_data = ()

    def __init__(self, pts: int | None) -> None:
        self.pts = pts


class _Container:
    def __init__(self, cancel_event: Event, stream_type: str) -> None:
        self._cancel_event = cancel_event
        self._stream_type = stream_type
        self.closed = False
        self.streams = (SimpleNamespace(index=0, type=stream_type),)

    def decode(self, _stream):
        yield _Frame(None if self._stream_type == "audio" else 0)
        self._cancel_event.set()
        while True:
            yield _Frame(0)

    def close(self) -> None:
        self.closed = True


def _header(stream_type: str) -> _pyav._StreamHeader:
    return _pyav._StreamHeader(
        container_stream_index=0,
        stream_type=stream_type,
        format_stream_id=0,
        time_base=Fraction(1, 25),
        start_time=None,
        duration=100,
        sample_rate=48_000 if stream_type == "audio" else None,
        coded_width_pixels=1 if stream_type == "video" else None,
        coded_height_pixels=1 if stream_type == "video" else None,
        pixel_aspect_ratio=None,
        average_rate=None,
        base_rate=None,
        guessed_rate=None,
        metadata=(),
        attached_picture=False,
    )


@pytest.mark.parametrize("stream_type", ["video", "audio"])
def test_probe_decode_loops_cooperatively_cancel_and_close_container(
    monkeypatch: pytest.MonkeyPatch,
    stream_type: str,
) -> None:
    cancel_event = Event()
    container = _Container(cancel_event, stream_type)
    monkeypatch.setattr(
        _pyav,
        "_open_input",
        lambda *_args, **_kwargs: container,
    )
    av = SimpleNamespace()
    path = Path("cancelled-media.mp4")

    with pytest.raises(_pyav._MediaProbeCancelled):
        if stream_type == "video":
            _pyav._probe_video(
                av,
                path,
                _header(stream_type),
                CadenceProbeMode.FULL_SCAN,
                cancel_event=cancel_event,
            )
        else:
            _pyav._probe_audio(
                av,
                path,
                _header(stream_type),
                cancel_event=cancel_event,
            )

    assert cancel_event.is_set()
    assert container.closed
