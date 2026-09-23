"""Language-independent exact-PTS frame selection vectors.

The vector file fixes the physical PTS selection rule for the native Program
Preview video session.  The runner drives the real native session on the
fixture media and compares exact rational presentation times; it does not
re-derive selection from Python semantics.
"""

from __future__ import annotations

import json
from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time
from movix.media import PreviewVideoSource, open_preview_video_session


NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
pytestmark = pytest.mark.skipif(
    not NATIVE_AVAILABLE,
    reason="native session is not built; run tools/native/build_native.py",
)

_MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
_VECTOR_ROOT = Path(__file__).parents[1] / "vectors" / "preview_video" / "v0_1"
_VECTOR_SCHEMA = "movix.preview_video_frame_selection.vector.v0.1"


def _load_cases() -> list[tuple[str, dict]]:
    document = json.loads(
        (_VECTOR_ROOT / "frame_selection.json").read_text(encoding="utf-8")
    )
    assert document["vector_schema"] == _VECTOR_SCHEMA
    return [(case["name"], case) for case in document["cases"]]


@pytest.mark.parametrize(
    ("name", "case"),
    _load_cases(),
    ids=[name for name, _ in _load_cases()],
)
def test_frame_selection_vectors(name: str, case: dict) -> None:
    binding = case["binding"]
    source = PreviewVideoSource(
        _MEDIA_ROOT / case["fixture"],
        ContainerStreamBinding(
            binding["container_stream_index"],
            StreamKind(binding["kind"]),
            binding["format_stream_id"],
        ),
    )
    session = open_preview_video_session(source)
    try:
        frame = session.decode_at(
            Time.seconds(Fraction(*case["target"])),
            generation=1,
        )
    finally:
        session.close()

    assert frame.presentation_time == Time.seconds(Fraction(*case["expected"]))
