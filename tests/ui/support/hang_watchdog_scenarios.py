"""Scenarios that only ever run in a subprocess owned by the watchdog tests.

``tests/ui/test_qt_hang_watchdog.py`` runs this module with a short
``MOVIX_UI_TEST_TIMEOUT_SECONDS`` bound because ``test_never_returns`` never
returns: it must abort its own process, never the main test run. The module is
not named ``test_*``, so an ordinary directory collection never picks it up -
pytest collects it only when this path is passed explicitly.

Each scenario records its progress in ``MOVIX_HANG_SCENARIO_PROGRESS`` so the
parent test can tell a completed step from an aborted one.
"""

from __future__ import annotations

import os
from pathlib import Path
import time
from collections.abc import Iterator

import pytest


def _record(name: str) -> None:
    path = Path(os.environ["MOVIX_HANG_SCENARIO_PROGRESS"])
    with path.open("a", encoding="utf-8") as stream:
        stream.write(f"{name}\n")


def test_returns_immediately() -> None:
    """One ordinary step that must finish well inside the bound."""

    _record("step-one-returned")


def test_records_a_second_step() -> None:
    """A second ordinary step, so two tests cancel two bounds."""

    _record("step-two-returned")


def test_never_returns() -> None:
    """The hang: control never comes back, like a blocked nested event loop.

    ``time.sleep`` releases the GIL exactly as a blocked Qt event loop does.
    A bare ``while True: pass`` would not model the defect: CPython 3.12+
    compiles it into a loop that never checks for thread switches, so the
    watchdog thread could not run and no bound of any kind would fire.
    """

    _record("step-three-hanging")
    while True:
        time.sleep(0.05)


@pytest.fixture(scope="session", autouse=True)
def _outlive_the_final_bound() -> Iterator[None]:
    """Keep the process alive after the last test for longer than the bound.

    Every test's watchdog must be cancelled when that test ends. If a timer
    survived, it would fire during this finalization - outside any test - and
    abort a process that finished all of its tests.
    """

    yield
    tail_seconds = float(
        os.environ.get("MOVIX_HANG_SCENARIO_TAIL_SECONDS", "0")
    )
    deadline = time.monotonic() + tail_seconds
    while time.monotonic() < deadline:
        pass
    _record("tail-survived")
