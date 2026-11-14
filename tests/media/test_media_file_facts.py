"""The one physical file identity and stat-revision rule of media facts.

Every observer, sampling, decode-source, export-revision and import-review
check reads the identity and the revision change through these two functions,
so the format, the missing-identity semantics and the non-regular-file rule
cannot drift between them.
"""

from __future__ import annotations

import os

import pytest

from movix.media import media_file_identity, media_file_revision_changed


class _Stat:
    """The subset of ``os.stat_result`` the identity rule reads."""

    def __init__(
        self,
        *,
        st_dev: object = 1,
        st_ino: object = 2,
        st_size: int = 10,
        st_mtime_ns: int = 1_000,
        st_mode: int = 0o100644,
    ) -> None:
        if st_dev is not None:
            self.st_dev = st_dev
        if st_ino is not None:
            self.st_ino = st_ino
        self.st_size = st_size
        self.st_mtime_ns = st_mtime_ns
        self.st_mode = st_mode


def test_identity_is_the_device_and_inode_pair(tmp_path) -> None:
    stat_result = os.stat(tmp_path)

    identity = media_file_identity(stat_result)

    assert identity == f"{stat_result.st_dev}:{stat_result.st_ino}"
    assert media_file_identity(stat_result) == identity


@pytest.mark.parametrize(
    "stat_result",
    [
        _Stat(st_dev=None),
        _Stat(st_ino=None),
        _Stat(st_dev=True),
        _Stat(st_ino=False),
        _Stat(st_dev="1"),
        _Stat(st_ino=2.0),
        object(),
    ],
)
def test_missing_or_non_integer_identity_stays_unknown(stat_result) -> None:
    assert media_file_identity(stat_result) is None


def test_zero_device_and_inode_stay_a_real_identity() -> None:
    # Some platform file systems report zero, and the identity stays the same
    # opaque string: it is not re-interpreted as a missing identity here.
    assert media_file_identity(_Stat(st_dev=0, st_ino=0)) == "0:0"


def test_same_stat_facts_are_not_a_revision_change() -> None:
    before = _Stat()
    after = _Stat()

    assert not media_file_revision_changed(before, after)


@pytest.mark.parametrize(
    "after",
    [
        _Stat(st_size=11),
        _Stat(st_mtime_ns=1_001),
        _Stat(st_ino=3),
        _Stat(st_dev=9),
        _Stat(st_mode=0o040755),
    ],
)
def test_size_time_identity_or_file_kind_change_is_a_revision_change(
    after: _Stat,
) -> None:
    assert media_file_revision_changed(_Stat(), after)


def test_two_unknown_identities_are_equal_but_not_a_present_one() -> None:
    assert not media_file_revision_changed(
        _Stat(st_dev=None), _Stat(st_dev=None)
    )
    assert media_file_revision_changed(_Stat(st_dev=None), _Stat())
