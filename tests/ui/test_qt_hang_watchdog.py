"""Process-level evidence for the per-test hang watchdog in ``conftest.py``.

A test blocked inside a nested Qt event loop never returns to pytest, so the
only bound that can report it is a process-level one. ``conftest.py`` arms
``faulthandler.dump_traceback_later(..., exit=True)`` per test and cancels it
when the test ends: the abort writes every thread stack and can never turn a
hang into a pass.

The aborting scenarios are executed in a child process - never here - and the
child is always killed and reaped if it outlives the work it was given. A
child that had to be killed is a failure of the watchdog, never a pass.
"""

from __future__ import annotations

from collections.abc import Mapping
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

import pytest


_REPO_ROOT = Path(__file__).parents[2]
_SCENARIOS = Path(__file__).parent / "support" / "hang_watchdog_scenarios.py"
_SCENARIO_MODULE = "tests/ui/support/hang_watchdog_scenarios.py"
# Generous: the child aborts on its own 1 s bound long before this, so reaching
# it means the watchdog failed to fire.
_CHILD_TIMEOUT_SECONDS = 120.0


def test_hung_test_aborts_the_process_with_its_stack(tmp_path: Path) -> None:
    """A hanging scenario ends bounded, named, and with a real stack dump."""

    dump = tmp_path / "stacks.log"
    progress = tmp_path / "progress.txt"
    started = time.monotonic()
    completed = _run_child(
        [
            f"{_SCENARIOS}::test_returns_immediately",
            f"{_SCENARIOS}::test_never_returns",
        ],
        environment={
            "MOVIX_UI_TEST_TIMEOUT_SECONDS": "1",
            "MOVIX_UI_HANG_DUMP": str(dump),
            "MOVIX_HANG_SCENARIO_PROGRESS": str(progress),
        },
        tmp_path=tmp_path,
    )
    elapsed = time.monotonic() - started

    assert completed.returncode != 0, (
        "the hanging child finished successfully; the watchdog did not fire"
    )
    assert elapsed < _CHILD_TIMEOUT_SECONDS, (
        f"the child took {elapsed:.1f} s, so only the parent bound ended it"
    )
    # The abort ends the run without pytest's summary line, so the record of
    # the step that completed first is the progress file plus the dot pytest
    # already flushed.
    assert progress.read_text(encoding="utf-8").splitlines() == [
        "step-one-returned",
        "step-three-hanging",
    ], (
        f"the child must run the completed step before it hangs:\n"
        f"{completed.stdout}"
    )
    assert completed.stdout.strip() == ".", (
        f"expected one completed step before the abort:\n{completed.stdout}"
    )

    # The bound fired for the hanging test only, and said which test it was.
    written = dump.read_text(encoding="utf-8")
    armed = [
        line.split("watchdog armed: ", 1)[1].split(" (", 1)[0]
        for line in written.splitlines()
        if "watchdog armed: " in line
    ]
    assert armed == [
        f"{_SCENARIO_MODULE}::test_returns_immediately",
        f"{_SCENARIO_MODULE}::test_never_returns",
    ], f"the dump must name the bounded tests in order:\n{written}"
    assert "Timeout" in written
    assert "in test_never_returns" in written, (
        "the dump must carry the hung frame:\n" + written
    )


def test_completed_tests_leave_no_watchdog_behind(tmp_path: Path) -> None:
    """Every test cancels its own bound, so the session outlives it."""

    dump = tmp_path / "stacks.log"
    progress = tmp_path / "progress.txt"
    completed = _run_child(
        [
            f"{_SCENARIOS}::test_returns_immediately",
            f"{_SCENARIOS}::test_records_a_second_step",
        ],
        environment={
            "MOVIX_UI_TEST_TIMEOUT_SECONDS": "1",
            "MOVIX_UI_HANG_DUMP": str(dump),
            "MOVIX_HANG_SCENARIO_PROGRESS": str(progress),
            # Longer than the bound: a surviving timer fires here.
            "MOVIX_HANG_SCENARIO_TAIL_SECONDS": "1.6",
        },
        tmp_path=tmp_path,
    )

    assert completed.returncode == 0, (
        "a completed session must not be aborted by a leftover watchdog:\n"
        f"{completed.stdout}\n{completed.stderr}"
    )
    assert "2 passed" in completed.stdout
    assert progress.read_text(encoding="utf-8").splitlines() == [
        "step-one-returned",
        "step-two-returned",
        "tail-survived",
    ]
    assert "Timeout" not in dump.read_text(encoding="utf-8")


def test_watchdog_is_armed_for_the_running_test(request: Any) -> None:
    """The per-test fixture really names the test it bounds."""

    from tests.ui import conftest

    assert conftest._HANG_WATCHDOG.armed_node_id == request.node.nodeid


def test_watchdog_arm_and_disarm_release_the_sink(
    request: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Arming books the test, disarming clears it, closing releases the file."""

    from tests.ui import conftest

    probe = conftest._HangWatchdog()
    sink = tmp_path / "probe.log"
    monkeypatch.setenv(conftest._HANG_WATCHDOG_DUMP_ENV, str(sink))
    # A bound no test will reach: this probe only checks the bookkeeping.
    monkeypatch.setenv(conftest._HANG_WATCHDOG_TIMEOUT_ENV, "3600")
    try:
        probe.arm("tests/ui/probe.py::example")
        assert probe.armed_node_id == "tests/ui/probe.py::example"
        assert sink.read_text(encoding="utf-8").strip()
    finally:
        probe.disarm()
        probe.close()
        # ``arm`` replaced this test's bound, so restore it: a hang after this
        # point must still be reported.
        conftest._HANG_WATCHDOG.arm(request.node.nodeid)
    assert probe.armed_node_id is None
    assert probe.sink_closed is True


@pytest.mark.parametrize("raw", ["abc", "0", "-5", "inf"])
def test_unusable_watchdog_bound_is_an_explicit_error(
    monkeypatch: pytest.MonkeyPatch,
    raw: str,
) -> None:
    """A bad bound must not silently disable the watchdog."""

    from tests.ui import conftest

    monkeypatch.setenv(conftest._HANG_WATCHDOG_TIMEOUT_ENV, raw)
    with pytest.raises(
        RuntimeError,
        match=f"{conftest._HANG_WATCHDOG_TIMEOUT_ENV} must be a positive "
        "number of seconds",
    ):
        conftest._hang_watchdog_timeout_seconds()


def test_missing_watchdog_bound_uses_the_documented_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui import conftest

    monkeypatch.delenv(conftest._HANG_WATCHDOG_TIMEOUT_ENV, raising=False)
    assert conftest._hang_watchdog_timeout_seconds() == (
        conftest._HANG_WATCHDOG_DEFAULT_TIMEOUT_SECONDS
    )


def test_watchdog_dump_must_be_a_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A directory sink is refused before any timer is armed."""

    from tests.ui import conftest

    monkeypatch.setenv(conftest._HANG_WATCHDOG_DUMP_ENV, str(tmp_path))
    probe = conftest._HangWatchdog()
    with pytest.raises(
        RuntimeError,
        match="must name a stack-dump file, not a directory",
    ):
        probe.arm("tests/ui/probe.py::example")
    assert probe.armed_node_id is None
    probe.close()


def _run_child(
    arguments: list[str],
    *,
    environment: Mapping[str, str],
    tmp_path: Path,
) -> subprocess.CompletedProcess[str]:
    """Run one child pytest session, always killing and reaping it."""

    child_env = dict(os.environ)
    child_env.pop("MOVIX_UI_TEST_TIMEOUT_SECONDS", None)
    child_env.pop("MOVIX_UI_HANG_DUMP", None)
    child_env.update(environment)
    command = [
        sys.executable,
        "-m",
        "pytest",
        *arguments,
        "-q",
        "-p",
        "no:cacheprovider",
        f"--basetemp={tmp_path / 'child-pytest'}",
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=str(_REPO_ROOT),
            env=child_env,
            capture_output=True,
            text=True,
            timeout=_CHILD_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as expired:
        # The child was killed here. That is a watchdog failure, never a pass.
        (tmp_path / "child-timeout-stdout.log").write_text(
            _as_text(expired.stdout), encoding="utf-8"
        )
        (tmp_path / "child-timeout-stderr.log").write_text(
            _as_text(expired.stderr), encoding="utf-8"
        )
        raise AssertionError(
            f"the child pytest session did not finish within "
            f"{_CHILD_TIMEOUT_SECONDS:.0f} s and had to be killed; see "
            f"{tmp_path}"
        ) from None
    if completed.returncode != 0:
        # Keep the evidence of a reported failure next to the stack dump.
        (tmp_path / "child-stdout.log").write_text(
            completed.stdout, encoding="utf-8"
        )
        (tmp_path / "child-stderr.log").write_text(
            completed.stderr, encoding="utf-8"
        )
    return completed


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)
