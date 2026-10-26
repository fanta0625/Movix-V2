"""User-scoped favorite media resources (MA-UC-001).

Favorites are user organization state: one stable resource key per media, a
small atomic JSON file, no media copy, no Project/history/dirty effect. A
missing file stays a favorite and is reported by the Media Panel's own
observation instead of being silently replaced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from movix.app.media_favorites import (
    MEDIA_FAVORITES_SCHEMA,
    MEDIA_FAVORITES_SAVE_FAILED,
    MEDIA_FAVORITES_UNREADABLE,
    MediaFavoritesOwner,
)

_KEY_A = "E:/media/a.mp4"
_KEY_B = "E:/media/b.wav"
_KEY_RELOCATED = "E:/media/moved/a.mp4"


def _owner(path: Path) -> MediaFavoritesOwner:
    return MediaFavoritesOwner(path)


def test_toggle_persists_and_reloads_exact_resource_keys(
    tmp_path: Path,
) -> None:
    path = tmp_path / "prefs" / "media_favorites.json"
    owner = _owner(path)
    assert owner.favorites() == frozenset()
    assert owner.status.available is True

    assert owner.toggle(_KEY_A) is True
    assert owner.toggle(_KEY_B) is True
    assert owner.favorites() == {_KEY_A, _KEY_B}
    assert path.exists()
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document == {
        "schema": MEDIA_FAVORITES_SCHEMA,
        "favorites": [
            {"resource_key": _KEY_A, "kind": "media"},
            {"resource_key": _KEY_B, "kind": "media"},
        ],
    }

    # A fresh owner (a restarted application) reads the same set.
    reopened = MediaFavoritesOwner(path)
    assert reopened.favorites() == {_KEY_A, _KEY_B}
    assert reopened.status.error_code is None


def test_same_path_is_one_favorite_and_names_do_not_matter() -> None:
    owner = MediaFavoritesOwner(None)
    assert owner.add(_KEY_A) is True
    # The key is the normalized media identity, not a display name: adding the
    # same file again changes nothing, whether it came from another Asset or
    # another Project.
    assert owner.add(_KEY_A) is False
    assert owner.toggle(_KEY_A) is False
    assert owner.favorites() == frozenset()


def test_removing_a_favorite_never_touches_the_resource(tmp_path: Path) -> None:
    media = tmp_path / "song.wav"
    media.write_bytes(b"payload")
    owner = _owner(tmp_path / "favorites.json")
    owner.add(_KEY_A)
    assert owner.remove(_KEY_A) is True
    assert media.read_bytes() == b"payload"
    assert owner.favorites() == frozenset()
    # Removing an absent favorite is a no-op, not an error.
    assert owner.remove(_KEY_A) is False


def test_relocate_only_follows_an_explicit_acceptance(tmp_path: Path) -> None:
    owner = _owner(tmp_path / "favorites.json")
    owner.add(_KEY_A)
    assert owner.relocate(_KEY_B, _KEY_RELOCATED) is False
    assert owner.favorites() == {_KEY_A}
    assert owner.relocate(_KEY_A, _KEY_RELOCATED) is True
    assert owner.favorites() == {_KEY_RELOCATED}
    # The new key is persisted too, so a restart keeps the restored location.
    assert MediaFavoritesOwner(
        tmp_path / "favorites.json"
    ).favorites() == {_KEY_RELOCATED}


def test_missing_media_stays_a_favorite(tmp_path: Path) -> None:
    owner = _owner(tmp_path / "favorites.json")
    owner.add(_KEY_A)  # no such file on disk
    # The owner never probes the file system entry; the Media Panel reports the
    # missing media from its own observation.
    assert owner.is_favorite(_KEY_A) is True
    assert MediaFavoritesOwner(
        tmp_path / "favorites.json"
    ).is_favorite(_KEY_A) is True


def test_unreadable_document_is_reported_and_not_overwritten(
    tmp_path: Path,
) -> None:
    path = tmp_path / "favorites.json"
    path.write_text("{ not json", encoding="utf-8")
    before = path.read_bytes()
    owner = MediaFavoritesOwner(path)
    assert owner.favorites() == frozenset()
    assert owner.status.error_code == MEDIA_FAVORITES_UNREADABLE
    # Merely loading never rewrites (and never destroys) the damaged document.
    assert path.read_bytes() == before
    # An explicit user action does write the new, valid document.
    assert owner.add(_KEY_A) is True
    assert MediaFavoritesOwner(path).favorites() == {_KEY_A}


def test_unknown_schema_is_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "favorites.json"
    path.write_text(
        json.dumps({"schema": "movix.media_favorites.v9", "favorites": []}),
        encoding="utf-8",
    )
    owner = MediaFavoritesOwner(path)
    assert owner.status.error_code == MEDIA_FAVORITES_UNREADABLE
    assert owner.favorites() == frozenset()


def test_save_failure_keeps_the_session_state_and_reports_it(
    tmp_path: Path,
) -> None:
    # A directory in the file position makes the atomic replace fail.
    path = tmp_path / "favorites.json"
    path.mkdir()
    owner = MediaFavoritesOwner(path)
    assert owner.add(_KEY_A) is True
    assert owner.favorites() == {_KEY_A}
    assert owner.status.error_code == MEDIA_FAVORITES_SAVE_FAILED
    assert owner.status.is_persistent is False


def test_invalid_keys_are_refused_before_any_write(tmp_path: Path) -> None:
    owner = _owner(tmp_path / "favorites.json")
    for value in ("", "   ", "bad" + chr(10) + "key",
                  "bad" + chr(0) + "key", 3, None):
        with pytest.raises(ValueError):
            owner.add(value)
    assert owner.favorites() == frozenset()
    assert not (tmp_path / "favorites.json").exists()
