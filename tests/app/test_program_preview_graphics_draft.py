"""The monitor graphics draft can only replace its own Program object."""

from types import SimpleNamespace

from movix.app._program_preview import _ProgramPreviewProjection


def _projection(draft: object) -> _ProgramPreviewProjection:
    projection = object.__new__(_ProgramPreviewProjection)
    projection._monitor_graphics_draft = draft
    return projection


def _layer(object_id: str, graphic: object) -> SimpleNamespace:
    return SimpleNamespace(object_id=object_id, graphics=graphic)


def test_draft_replaces_only_its_own_object() -> None:
    accepted = object()
    draft = SimpleNamespace(id="title-1", text="typing")
    projection = _projection(draft)

    assert (
        projection._graphics_value(_layer("title-1", accepted)) is draft
    )
    # Another object (or a stale draft after a target change) keeps its value.
    assert projection._graphics_value(_layer("title-2", accepted)) is accepted


def test_cleared_draft_restores_the_persisted_object() -> None:
    accepted = object()
    projection = _projection(None)
    assert projection._graphics_value(_layer("title-1", accepted)) is accepted


def test_draft_without_identity_never_replaces_an_object() -> None:
    accepted = object()
    projection = _projection(SimpleNamespace(text="typing"))
    assert projection._graphics_value(_layer("title-1", accepted)) is accepted
