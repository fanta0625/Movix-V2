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
