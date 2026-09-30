"""Core-owned pure local-file observation value and invariants."""

from __future__ import annotations

import dataclasses

import movix.core as core
from movix.core import LocalFileObservation, LocalFileType


def test_public_import_and_identity_are_stable() -> None:
    assert core.LocalFileObservation is LocalFileObservation
    assert core.LocalFileType is LocalFileType
    assert len(set(core.__all__)) == len(core.__all__)
    assert "LocalFileObservation" in core.__all__
    assert "LocalFileType" in core.__all__


def test_value_is_frozen_slots_dataclass_without_io_fields() -> None:
    field_names = {field.name for field in dataclasses.fields(LocalFileObservation)}
    assert field_names == {
        "canonical_path",
        "file_type",
        "device",
        "file_id",
        "size_bytes",
        "mtime_ns",
        "ctime_ns",
    }
    assert LocalFileObservation.__dataclass_params__.frozen
    assert hasattr(LocalFileObservation, "__slots__")
    observation = LocalFileObservation("C:/tmp/a.mp4", LocalFileType.MISSING)
    try:
        observation.canonical_path = "other"  # type: ignore[misc]
    except dataclasses.FrozenInstanceError:
        pass
    else:  # pragma: no cover - frozen contract violation
        raise AssertionError("LocalFileObservation must be frozen")


def test_missing_observation_forbids_identity_facts() -> None:
    observation = LocalFileObservation("C:/tmp/a.mp4", LocalFileType.MISSING)
    assert not observation.existed
    assert not observation.is_regular_file
    assert observation.identity_key is None
    for field_name in ("device", "file_id", "size_bytes", "mtime_ns", "ctime_ns"):
        try:
            LocalFileObservation(
                "C:/tmp/a.mp4",
                LocalFileType.MISSING,
                **{field_name: 1},
            )
        except ValueError:
            continue
        raise AssertionError(f"missing observation accepted {field_name}")


def test_existing_observation_requires_full_identity_facts() -> None:
    try:
        LocalFileObservation("C:/tmp/a.mp4", LocalFileType.REGULAR_FILE)
    except TypeError:
        pass
    else:  # pragma: no cover - invariant violation
        raise AssertionError("existing observation accepted missing facts")

    observation = LocalFileObservation(
        "C:/tmp/a.mp4",
        LocalFileType.REGULAR_FILE,
        7,
        11,
        1024,
        12,
        13,
    )
    assert observation.existed
    assert observation.is_regular_file
    assert observation.identity_key == "object:7:11"


def test_negative_size_is_rejected() -> None:
    try:
        LocalFileObservation(
            "C:/tmp/a.mp4",
            LocalFileType.REGULAR_FILE,
            7,
            11,
            -1,
            12,
            13,
        )
    except ValueError:
        pass
    else:  # pragma: no cover - invariant violation
        raise AssertionError("negative size accepted")


def test_boolean_is_not_accepted_as_integer_identity() -> None:
    try:
        LocalFileObservation(
            "C:/tmp/a.mp4",
            LocalFileType.REGULAR_FILE,
            True,
            11,
            1,
            12,
            13,
        )
    except TypeError:
        pass
    else:  # pragma: no cover - invariant violation
        raise AssertionError("bool accepted as device")
