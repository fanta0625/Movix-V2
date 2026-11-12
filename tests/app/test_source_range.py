"""Tests for SourceRange and SourceRangeSession."""

import pytest

from movix.core import Time, TimeRange
from movix.app.source_range import SourceRange, SourceRangeSession


def test_source_range_unset_and_set() -> None:
    unset = SourceRange.unset(
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )
    assert not unset.is_set
    assert unset.in_time is None
    assert unset.out_time is None
    assert unset.duration is None
    assert unset.time_range is None
    assert not unset.contains(Time(1, 1))

    # Valid set range
    active = SourceRange.from_points(
        in_time=Time(1, 1),
        out_time=Time(5, 1),
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )
    assert active.is_set
    assert active.in_time == Time(1, 1)
    assert active.out_time == Time(5, 1)
    assert active.duration == Time(4, 1)
    assert active.time_range == TimeRange(start=Time(1, 1), duration=Time(4, 1))
    assert active.contains(Time(1, 1))
    assert active.contains(Time(3, 1))
    assert not active.contains(Time(5, 1))
    assert not active.contains(Time(0, 1))


def test_source_range_validation_rejections() -> None:
    # in_time == out_time (empty range)
    with pytest.raises(ValueError, match="in_time < out_time"):
        SourceRange.from_points(
            in_time=Time(2, 1),
            out_time=Time(2, 1),
        )

    # in_time > out_time (reversed range)
    with pytest.raises(ValueError, match="in_time < out_time"):
        SourceRange.from_points(
            in_time=Time(3, 1),
            out_time=Time(2, 1),
        )

    # float rejected
    with pytest.raises(TypeError, match="Time instances, not float"):
        SourceRange.from_points(
            in_time=1.0,  # type: ignore
            out_time=Time(5, 1),
        )

    # in_time < source_start
    with pytest.raises(ValueError, match="cannot be earlier than source_start"):
        SourceRange.from_points(
            in_time=Time(1, 1),
            out_time=Time(5, 1),
            source_start=Time(2, 1),
        )

    # out_time > source_end
    with pytest.raises(ValueError, match="cannot be later than source_end"):
        SourceRange.from_points(
            in_time=Time(1, 1),
            out_time=Time(11, 1),
            source_end=Time(10, 1),
        )

    # Partial range (one None, one Time)
    with pytest.raises(ValueError, match="Both in_time and out_time must be set or both must be None"):
        SourceRange(in_time=Time(1, 1), out_time=None)


def test_source_range_with_in_and_out_endpoints() -> None:
    # Start unset with bounds [0, 10]
    range0 = SourceRange.unset(source_start=Time(0, 1), source_end=Time(10, 1))

    # Setting In when unset -> out_time becomes source_end (10s)
    range1 = range0.with_in_time(Time(2, 1))
    assert range1.is_set
    assert range1.in_time == Time(2, 1)
    assert range1.out_time == Time(10, 1)

    # Updating Out point
    range2 = range1.with_out_time(Time(7, 1))
    assert range2.in_time == Time(2, 1)
    assert range2.out_time == Time(7, 1)

    # Updating In point
    range3 = range2.with_in_time(Time(4, 1))
    assert range3.in_time == Time(4, 1)
    assert range3.out_time == Time(7, 1)

    # In >= Out rejection
    with pytest.raises(ValueError, match="must be strictly less than Out point"):
        range3.with_in_time(Time(7, 1))

    with pytest.raises(ValueError, match="must be strictly less than Out point"):
        range3.with_in_time(Time(8, 1))

    # Out <= In rejection
    with pytest.raises(ValueError, match="must be strictly greater than In point"):
        range3.with_out_time(Time(4, 1))

    with pytest.raises(ValueError, match="must be strictly greater than In point"):
        range3.with_out_time(Time(3, 1))

    # Clear back to unset
    cleared = range3.clear()
    assert not cleared.is_set
    assert cleared.source_start == Time(0, 1)
    assert cleared.source_end == Time(10, 1)


def test_source_range_session_per_stream_isolation() -> None:
    session = SourceRangeSession()
    assert session.range_count == 0

    # Asset A, stream 1
    session.set_in_point(
        "asset-A",
        "stream-1",
        Time(1, 1),
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )
    session.set_out_point(
        "asset-A",
        "stream-1",
        Time(4, 1),
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )

    # Asset A, stream 2
    session.set_in_point(
        "asset-A",
        "stream-2",
        Time(2, 1),
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )
    session.set_out_point(
        "asset-A",
        "stream-2",
        Time(8, 1),
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )

    # Asset B, stream 1
    session.set_in_point(
        "asset-B",
        "stream-1",
        Time(3, 1),
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )
    session.set_out_point(
        "asset-B",
        "stream-1",
        Time(6, 1),
        source_start=Time(0, 1),
        source_end=Time(10, 1),
    )

    assert session.range_count == 3
    assert session.has_range("asset-A", "stream-1")
    assert session.has_range("asset-A", "stream-2")
    assert session.has_range("asset-B", "stream-1")
    assert not session.has_range("asset-B", "stream-2")
    assert session.get_range("asset-B", "stream-2") is None

    # Check isolation of values
    range_a1 = session.get_range("asset-A", "stream-1")
    assert range_a1 is not None
    assert range_a1.in_time == Time(1, 1)
    assert range_a1.out_time == Time(4, 1)

    range_a2 = session.get_range("asset-A", "stream-2")
    assert range_a2 is not None
    assert range_a2.in_time == Time(2, 1)
    assert range_a2.out_time == Time(8, 1)

    range_b1 = session.get_range("asset-B", "stream-1")
    assert range_b1 is not None
    assert range_b1.in_time == Time(3, 1)
    assert range_b1.out_time == Time(6, 1)


def test_source_range_session_rejection_preserves_existing() -> None:
    session = SourceRangeSession()
    session.set_range(
        "asset-1",
        "stream-1",
        SourceRange.from_points(
            in_time=Time(2, 1),
            out_time=Time(6, 1),
            source_start=Time(0, 1),
            source_end=Time(10, 1),
        ),
    )

    # Attempt to set In >= Out (7s >= 6s) -> rejected
    with pytest.raises(ValueError, match="must be strictly less than Out point"):
        session.set_in_point(
            "asset-1",
            "stream-1",
            Time(7, 1),
            source_start=Time(0, 1),
            source_end=Time(10, 1),
        )

    # Verify original range was preserved intact
    current = session.get_range("asset-1", "stream-1")
    assert current is not None
    assert current.in_time == Time(2, 1)
    assert current.out_time == Time(6, 1)

    # Attempt to set Out <= In (1s <= 2s) -> rejected
    with pytest.raises(ValueError, match="must be strictly greater than In point"):
        session.set_out_point(
            "asset-1",
            "stream-1",
            Time(1, 1),
            source_start=Time(0, 1),
            source_end=Time(10, 1),
        )

    # Still preserved
    current2 = session.get_range("asset-1", "stream-1")
    assert current2 is not None
    assert current2.in_time == Time(2, 1)
    assert current2.out_time == Time(6, 1)


def test_source_range_session_invalidation_policies() -> None:
    session = SourceRangeSession()
    session.set_range(
        "asset-1",
        "stream-1",
        SourceRange.from_points(Time(1, 1), Time(4, 1), source_end=Time(10, 1)),
    )
    session.set_range(
        "asset-1",
        "stream-2",
        SourceRange.from_points(Time(2, 1), Time(5, 1), source_end=Time(10, 1)),
    )
    session.set_range(
        "asset-2",
        "stream-1",
        SourceRange.from_points(Time(1, 1), Time(3, 1), source_end=Time(10, 1)),
    )

    # Compatible relink preserves ranges
    preserved = session.handle_relink(
        "asset-1",
        is_compatible=True,
        baseline_unchanged=True,
    )
    assert preserved is True
    assert session.has_range("asset-1", "stream-1")
    assert session.has_range("asset-1", "stream-2")

    # Incompatible relink clears ranges for asset-1
    cleared = session.handle_relink(
        "asset-1",
        is_compatible=False,
        baseline_unchanged=True,
    )
    assert cleared is False
    assert not session.has_range("asset-1", "stream-1")
    assert not session.has_range("asset-1", "stream-2")
    # asset-2 is unaffected
    assert session.has_range("asset-2", "stream-1")

    # Reset and test handle_changed
    session.set_range(
        "asset-1",
        "stream-1",
        SourceRange.from_points(Time(1, 1), Time(4, 1), source_end=Time(10, 1)),
    )
    session.handle_changed("asset-1")
    assert not session.has_range("asset-1", "stream-1")

    # Reset and test handle_replace
    session.set_range(
        "asset-1",
        "stream-1",
        SourceRange.from_points(Time(1, 1), Time(4, 1), source_end=Time(10, 1)),
    )
    session.handle_replace("asset-1")
    assert not session.has_range("asset-1", "stream-1")

    # Reset and test handle_stream_reselect
    session.set_range(
        "asset-1",
        "stream-1",
        SourceRange.from_points(Time(1, 1), Time(4, 1), source_end=Time(10, 1)),
    )
    session.handle_stream_reselect("asset-1")
    assert not session.has_range("asset-1", "stream-1")

    # clear_all
    session.clear_all()
    assert session.range_count == 0
    assert session.all_ranges() == {}


def test_source_range_full_source_and_error_paths() -> None:
    full = SourceRange.full_source(
        source_start=Time(1, 1),
        source_end=Time(10, 1),
        presentation_offset=Time(1, 1),
    )
    assert full.is_set
    assert full.in_time == Time(1, 1)
    assert full.out_time == Time(10, 1)
    assert full.duration == Time(9, 1)

    # with_in_time with non-Time
    with pytest.raises(TypeError, match="must be a Time instance"):
        full.with_in_time(1.0)  # type: ignore

    # with_out_time with non-Time
    with pytest.raises(TypeError, match="must be a Time instance"):
        full.with_out_time("2.0")  # type: ignore

    # unset range without source_end cannot set In point
    unset_open = SourceRange.unset(source_start=Time.zero(), source_end=None)
    with pytest.raises(ValueError, match="without known source_end"):
        unset_open.with_in_time(Time(1, 1))

    # set_range with None or unset range removes from session
    session = SourceRangeSession()
    session.set_range("a", "s", full)
    assert session.has_range("a", "s")

    session.set_range("a", "s", None)
    assert not session.has_range("a", "s")

    session.set_range("a", "s", full)
    session.set_range("a", "s", SourceRange.unset())
    assert not session.has_range("a", "s")

    # clear_range on non-existent is a safe no-op
    session.clear_range("unknown", "unknown")
    assert session.range_count == 0



def test_source_range_clear_single_endpoint_keeps_the_other_mark() -> None:
    full = SourceRange.from_points(
        Time(2, 1),
        Time(6, 1),
        source_start=Time(1, 1),
        source_end=Time(9, 1),
    )

    cleared_in = full.cleared_in()
    assert cleared_in.in_time == Time(1, 1)
    assert cleared_in.out_time == Time(6, 1)
    assert cleared_in.is_set is True

    cleared_out = full.cleared_out()
    assert cleared_out.in_time == Time(2, 1)
    assert cleared_out.out_time == Time(9, 1)

    # Idempotent at the boundary and a no-op for an unset range.
    assert cleared_in.cleared_in() is cleared_in
    assert cleared_out.cleared_out() is cleared_out
    unset = SourceRange.unset(source_start=Time(1, 1), source_end=Time(9, 1))
    assert unset.cleared_in() is unset
    assert unset.cleared_out() is unset

    # Without a provable source end the Out endpoint must not be invented.
    unknown_end = SourceRange.from_points(Time(2, 1), Time(6, 1))
    with pytest.raises(ValueError, match="source_end"):
        unknown_end.cleared_out()

    # Clearing an endpoint never moves a transport position and never breaks
    # the In < Out invariant.
    assert cleared_in.in_time < cleared_in.out_time
    assert cleared_out.in_time < cleared_out.out_time


def test_source_range_session_clears_one_endpoint_at_a_time() -> None:
    session = SourceRangeSession()
    session.set_range(
        "asset-1",
        "stream-v1",
        SourceRange.from_points(
            Time(2, 1),
            Time(6, 1),
            source_start=Time(1, 1),
            source_end=Time(9, 1),
        ),
    )

    updated_in = session.clear_in_point("asset-1", "stream-v1")
    assert updated_in is not None
    assert updated_in.in_time == Time(1, 1)
    assert updated_in.out_time == Time(6, 1)
    stored = session.get_range("asset-1", "stream-v1")
    assert stored is not None and stored.in_time == Time(1, 1)

    updated_out = session.clear_out_point("asset-1", "stream-v1")
    assert updated_out is not None
    assert updated_out.in_time == Time(1, 1)
    assert updated_out.out_time == Time(9, 1)

    # An unset range has no endpoint to clear.
    session.clear_range("asset-1", "stream-v1")
    assert session.clear_in_point("asset-1", "stream-v1") is None
    assert session.clear_out_point("asset-1", "stream-v1") is None
