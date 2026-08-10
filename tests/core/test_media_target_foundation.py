from __future__ import annotations

from dataclasses import fields

import pytest

from movix.core._media_target import (
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    _MediaTargetValidationError,
    MediaPathFlavor,
)


@pytest.mark.parametrize(
    ("flavor", "path"),
    (
        (MediaPathFlavor.WINDOWS, "C:/"),
        (MediaPathFlavor.WINDOWS, "C:/Media/Camera.mov"),
        (MediaPathFlavor.WINDOWS, "//server/share"),
        (MediaPathFlavor.WINDOWS, "//server/share/Media/Camera.mov"),
        (MediaPathFlavor.POSIX, "/"),
        (MediaPathFlavor.POSIX, "/media/camera.mov"),
    ),
)
def test_local_target_accepts_canonical_known_flavors(
    flavor: MediaPathFlavor, path: str
) -> None:
    target = LocalSemanticMediaTarget(flavor, path)

    assert target.path_flavor is flavor
    assert target.normalized_absolute_path == path


def test_foreign_host_flavors_are_lexically_constructible() -> None:
    windows_target = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS, "C:/foreign-host/path"
    )
    posix_target = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX, "/foreign-host/path"
    )

    assert windows_target.path_flavor is MediaPathFlavor.WINDOWS
    assert posix_target.path_flavor is MediaPathFlavor.POSIX


@pytest.mark.parametrize(
    ("flavor", "path"),
    (
        (MediaPathFlavor.WINDOWS, "c:/media"),
        (MediaPathFlavor.WINDOWS, "C:"),
        (MediaPathFlavor.WINDOWS, "C://media"),
        (MediaPathFlavor.WINDOWS, "C:/media/"),
        (MediaPathFlavor.WINDOWS, "C:/media/./camera.mov"),
        (MediaPathFlavor.WINDOWS, "C:/media/../camera.mov"),
        (MediaPathFlavor.WINDOWS, "//server"),
        (MediaPathFlavor.WINDOWS, "//server/share/"),
        (MediaPathFlavor.WINDOWS, "//server/share//camera.mov"),
        (MediaPathFlavor.POSIX, "media/camera.mov"),
        (MediaPathFlavor.POSIX, "./media/camera.mov"),
        (MediaPathFlavor.POSIX, "/media/./camera.mov"),
        (MediaPathFlavor.POSIX, "/media/../camera.mov"),
        (MediaPathFlavor.POSIX, "/media//camera.mov"),
        (MediaPathFlavor.POSIX, "/media/"),
        (MediaPathFlavor.POSIX, "//media/camera.mov"),
        (MediaPathFlavor.POSIX, "C:/media/camera.mov"),
        (MediaPathFlavor.POSIX, "/media\x00/camera.mov"),
        (MediaPathFlavor.WINDOWS, "C:\\media\\camera.mov"),
    ),
)
def test_local_target_rejects_non_canonical_paths(
    flavor: MediaPathFlavor, path: str
) -> None:
    with pytest.raises(_MediaTargetValidationError) as raised:
        LocalSemanticMediaTarget(flavor, path)

    assert raised.value.reason == "invalid_local_path"


def test_unknown_path_flavor_is_rejected() -> None:
    with pytest.raises(_MediaTargetValidationError) as raised:
        LocalSemanticMediaTarget("windows-native", "C:/media/camera.mov")  # type: ignore[arg-type]

    assert raised.value.reason == "unsupported_path_flavor"


@pytest.mark.parametrize("locator", ("legacy://asset?id=1", "  legacy value  "))
def test_opaque_target_preserves_exact_locator(locator: str) -> None:
    target = OpaqueLegacyMediaTarget(locator)

    assert target.locator == locator
    assert not hasattr(target, "resolved_location_key")


@pytest.mark.parametrize("locator", ("", " ", "\t\n"))
def test_opaque_target_rejects_empty_or_whitespace_locator(locator: str) -> None:
    with pytest.raises(_MediaTargetValidationError) as raised:
        OpaqueLegacyMediaTarget(locator)

    assert raised.value.reason == "invalid_opaque_locator"


def test_targets_are_frozen_slotted_and_hashable() -> None:
    local = LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, "C:/media/camera.mov")
    same_local = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS, "C:/media/camera.mov"
    )
    opaque = OpaqueLegacyMediaTarget("legacy://asset")

    assert not hasattr(local, "__dict__")
    assert not hasattr(opaque, "__dict__")
    assert tuple(field.name for field in fields(local)) == (
        "path_flavor",
        "normalized_absolute_path",
    )
    assert local == same_local
    assert hash(local) == hash(same_local)
    assert local != opaque
    with pytest.raises((AttributeError, TypeError)):
        local.normalized_absolute_path = "C:/other"  # type: ignore[misc]


def test_resolved_location_key_is_canonical_and_flavor_sensitive() -> None:
    windows = LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, "C:/media/camera.mov")
    posix = LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/media/camera.mov")

    assert windows.resolved_location_key == (
        "local-path.v0.1|windows|C:/media/camera.mov"
    )
    assert posix.resolved_location_key == (
        "local-path.v0.1|posix|/media/camera.mov"
    )
    assert windows.resolved_location_key != posix.resolved_location_key


def test_target_validation_does_not_use_cwd_or_filesystem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("filesystem or cwd access is forbidden")

    monkeypatch.setattr("os.getcwd", fail)
    monkeypatch.setattr("os.stat", fail)
    monkeypatch.setattr("pathlib.Path.cwd", fail)

    assert LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS, "C:/media/camera.mov"
    ).resolved_location_key.endswith("|C:/media/camera.mov")
    assert OpaqueLegacyMediaTarget("legacy://asset").locator == "legacy://asset"
