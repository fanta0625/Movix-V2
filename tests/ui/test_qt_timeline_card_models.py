"""Incremental row/role reconciliation for the private Timeline card models.

These tests pin the *notification shape* (insert/remove/dataChanged) rather
than only the final row values, because recreating a delegate is what reloads
an already-decoded filmstrip image.
"""

from __future__ import annotations

import importlib.util

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _sample(
    key: str,
    x: float,
    *,
    state: str = "ready",
    token: str | None = None,
    width: float = 80.0,
) -> dict[str, object]:
    resolved = key if token is None else token
    return {
        "sampleKey": key,
        "token": resolved,
        "state": state,
        "x": x,
        "width": width,
        "source": f"image://token/{resolved}" if resolved else "",
    }


class _Recorder:
    def __init__(self, model: object) -> None:
        self.events: list[tuple[object, ...]] = []
        model.rowsInserted.connect(
            lambda _p, first, last: self.events.append(("ins", first, last))
        )
        model.rowsRemoved.connect(
            lambda _p, first, last: self.events.append(("rem", first, last))
        )
        model.dataChanged.connect(
            lambda top_left, _bottom_right, roles: self.events.append(
                ("chg", top_left.row(), tuple(roles))
            )
        )
        model.rowsMoved.connect(
            lambda _p, first, last, _q, dest: self.events.append(
                ("move", first, last, dest)
            )
        )
        model.modelReset.connect(lambda: self.events.append(("reset",)))

    def clear(self) -> None:
        self.events.clear()

    def kinds(self) -> list[str]:
        return [event[0] for event in self.events]


def _samples_model():
    from movix.ui.qt._timeline_card_models import (
        _TimelineFilmstripSamplesModel,
    )

    return _TimelineFilmstripSamplesModel()


def _cards_model():
    from movix.ui.qt._timeline_card_models import _TimelineCardsModel

    return _TimelineCardsModel()


def test_scroll_keeps_overlapping_sample_rows() -> None:
    model = _samples_model()
    recorder = _Recorder(model)
    model.set_samples([_sample("A", 0), _sample("B", 80), _sample("C", 160)])
    recorder.clear()

    model.set_samples([_sample("B", 80), _sample("C", 160), _sample("D", 240)])

    # A left the window and D entered it; B and C were never touched.
    assert recorder.events == [("rem", 0, 0), ("ins", 2, 2)]
    assert [
        model.sampleKey(row) for row in range(model.rowCount())
    ] == ["B", "C", "D"]


def test_geometry_change_only_updates_the_x_role() -> None:
    from movix.ui.qt._timeline_card_models import (
        _TimelineFilmstripSamplesModel,
    )

    model = _samples_model()
    recorder = _Recorder(model)
    model.set_samples([_sample("B", 0), _sample("C", 80)])
    recorder.clear()

    model.set_samples([_sample("B", 10), _sample("C", 90)])

    assert recorder.kinds() == ["chg", "chg"]
    assert all(
        roles == (_TimelineFilmstripSamplesModel.XRole,)
        for _kind, _row, roles in recorder.events
    )


def test_pending_to_ready_updates_roles_without_recreating_the_row() -> None:
    from movix.ui.qt._timeline_card_models import (
        _TimelineFilmstripSamplesModel,
    )

    model = _samples_model()
    recorder = _Recorder(model)
    model.set_samples(
        [
            _sample("B", 0, state="pending", token=""),
            _sample("C", 80),
        ]
    )
    recorder.clear()

    model.set_samples([_sample("B", 0), _sample("C", 80)])

    assert recorder.kinds() == ["chg"]
    _kind, row, roles = recorder.events[0]
    assert row == 0
    assert set(roles) == {
        _TimelineFilmstripSamplesModel.TokenRole,
        _TimelineFilmstripSamplesModel.StateRole,
        _TimelineFilmstripSamplesModel.SourceRole,
    }
    assert model.sampleKey(0) == "B"


def test_card_insert_and_delete_are_single_row_changes() -> None:
    model = _cards_model()
    recorder = _Recorder(model)
    model.set_keys(["c0", "c1", "c2"])
    recorder.clear()

    # Insert ahead of every existing Clip.
    model.set_keys(["new", "c0", "c1", "c2"])
    assert recorder.events == [("ins", 0, 0)]
    recorder.clear()

    # Delete the first Clip.
    model.set_keys(["c0", "c1", "c2"])
    assert recorder.events == [("rem", 0, 0)]
    assert model.keys() == ["c0", "c1", "c2"]


@pytest.mark.parametrize("shift", [0, 10, -10])
def test_waveform_overlap_reconciliation_uses_linear_comparisons(
    shift: int,
) -> None:
    from movix.ui.qt._timeline_card_models import _common_key_subsequence

    comparisons = 0

    class CountedKey(str):
        __hash__ = str.__hash__

        def __eq__(self, other):
            nonlocal comparisons
            comparisons += 1
            return super().__eq__(other)

    count = 1024
    previous = [CountedKey(str(index)) for index in range(count)]
    current = [CountedKey(str(index + shift)) for index in range(count)]
    kept = _common_key_subsequence(previous, current)
    assert len(kept) == count - abs(shift)
    # Pin work growth, not a machine-dependent timing threshold.
    assert comparisons < 10 * count


def test_waveform_scroll_preserves_retained_rows_and_peaks() -> None:
    from movix.ui.qt._timeline_card_models import _TimelineWaveformSamplesModel

    model = _TimelineWaveformSamplesModel()
    recorder = _Recorder(model)
    samples = [
        {
            "sampleKey": str(index),
            "x": index * 3,
            "width": 3,
            "state": "ready",
            "minimum": -0.5,
            "maximum": 0.75,
        }
        for index in range(610)
    ]
    model.set_samples(samples[:600])
    from PySide6.QtCore import QPersistentModelIndex

    retained = QPersistentModelIndex(model.index(10, 0))
    recorder.clear()
    model.set_samples(samples[10:])
    assert retained.isValid()
    assert retained.row() == 0
    assert retained.data(model.SampleKeyRole) == "10"
    assert recorder.events[0] == ("move", 0, 9, 600)
    assert recorder.kinds() == ["move"] + ["chg"] * 10
    assert model.sampleKey(0) == "10"
    assert model.rowCount() == 600
    assert model.data(model.index(0), model.MinRole) == -0.5
    assert model.data(model.index(0), model.MaxRole) == 0.75
    recorder.clear()
    model.set_samples(samples[:600])
    assert recorder.events[0] == ("move", 590, 599, 0)
    assert recorder.kinds() == ["move"] + ["chg"] * 10
    assert model.sampleKey(0) == "0"
    assert model.sampleKey(599) == "599"
    assert retained.row() == 10
    assert retained.data(model.SampleKeyRole) == "10"


def test_card_reorder_keeps_the_common_rows_without_reset() -> None:
    model = _cards_model()
    recorder = _Recorder(model)
    model.set_keys(["c0", "c1", "c2"])
    recorder.clear()

    model.set_keys(["c2", "c1", "c0"])

    assert "reset" not in recorder.kinds()
    # At least one common row is kept (no full remove/insert churn).
    removed = sum(
        last - first + 1
        for kind, first, last in recorder.events
        if kind == "rem"
    )
    assert 0 < removed < 3
    assert model.keys() == ["c2", "c1", "c0"]
