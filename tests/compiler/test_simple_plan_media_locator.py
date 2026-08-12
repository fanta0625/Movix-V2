from __future__ import annotations

from copy import deepcopy
from fractions import Fraction
from importlib import import_module
import os
from pathlib import Path

import pytest

from movix.compiler import compile_simple_plan
from movix.core import (
    CoreError,
    ErrorCode,
    FrameRate,
    MediaLocatorCodecError,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
)

from tests.compiler.test_simple_plan import make_plan


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _compile(plan: object, context: ProjectDocumentContext):
    return compile_simple_plan(
        plan,
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=_settings(),
        project_document_context=context,
    )


def _plan_with_uri(uri: object, *, include_uri: bool = True) -> dict[str, object]:
    plan = make_plan()
    asset = plan["assets"][0]
    assert isinstance(asset, dict)
    if include_uri:
        asset["uri"] = uri
    else:
        del asset["uri"]
    return plan


def _assert_invalid_asset(
    plan: object,
    context: ProjectDocumentContext,
    reason: str,
) -> None:
    with pytest.raises(CoreError) as raised:
        _compile(plan, context)

    error = raised.value
    assert error.code is ErrorCode.INVALID_ASSET
    assert error.path == "assets[0].uri"
    assert error.details["locator_reason"] == reason


@pytest.mark.parametrize(
    ("context", "locator", "flavor", "path"),
    (
        (
            ProjectDocumentContext(
                MediaPathFlavor.POSIX, "/workspace/project/Edit.mov"
            ),
            "media/clip.mov",
            MediaPathFlavor.POSIX,
            "/workspace/project/media/clip.mov",
        ),
        (
            ProjectDocumentContext(
                MediaPathFlavor.WINDOWS, "C:/workspace/project/Edit.mov"
            ),
            "media/clip.mov",
            MediaPathFlavor.WINDOWS,
            "C:/workspace/project/media/clip.mov",
        ),
        (
            ProjectDocumentContext(
                MediaPathFlavor.POSIX, "/workspace/project/Edit.mov"
            ),
            "../shared/clip.mov",
            MediaPathFlavor.POSIX,
            "/workspace/shared/clip.mov",
        ),
        (
            ProjectDocumentContext(
                MediaPathFlavor.WINDOWS, "C:/workspace/project/Edit.mov"
            ),
            "../shared/clip.mov",
            MediaPathFlavor.WINDOWS,
            "C:/workspace/shared/clip.mov",
        ),
        (
            ProjectDocumentContext(
                MediaPathFlavor.WINDOWS, "C:/workspace/project/Edit.mov"
            ),
            "C:/outside/clip.mov",
            MediaPathFlavor.WINDOWS,
            "C:/outside/clip.mov",
        ),
        (
            ProjectDocumentContext(
                MediaPathFlavor.WINDOWS, "C:/workspace/project/Edit.mov"
            ),
            "/outside/clip.mov",
            MediaPathFlavor.POSIX,
            "/outside/clip.mov",
        ),
        (
            ProjectDocumentContext(
                MediaPathFlavor.POSIX, "/workspace/project/Edit.mov"
            ),
            "file:///C:/outside/clip.mov",
            MediaPathFlavor.WINDOWS,
            "C:/outside/clip.mov",
        ),
        (
            ProjectDocumentContext(
                MediaPathFlavor.WINDOWS, "C:/workspace/project/Edit.mov"
            ),
            "file:///workspace/outside/clip.mov",
            MediaPathFlavor.POSIX,
            "/workspace/outside/clip.mov",
        ),
    ),
)
def test_compiler_resolves_strict_local_locator_from_document_context(
    context: ProjectDocumentContext,
    locator: str,
    flavor: MediaPathFlavor,
    path: str,
) -> None:
    project = _compile(_plan_with_uri(locator), context)
    asset = project.get_asset("asset-camera-a")

    target = asset.semantic_media_target
    assert target.path_flavor is flavor
    assert target.normalized_absolute_path == path
    assert asset.expected_media_baseline is None
    assert not hasattr(asset, "uri")
    assert "uri" not in asset.metadata


@pytest.mark.parametrize(
    "locator",
    (
        "s3://bucket/clip.mov",
        "file:///C:/bad%ZZ.mov",
        "C:relative/clip.mov",
        "media/clip\x00.mov",
    ),
)
def test_compiler_rejects_all_unsupported_local_locators(
    locator: str,
) -> None:
    _assert_invalid_asset(
        _plan_with_uri(locator),
        ProjectDocumentContext(MediaPathFlavor.POSIX, "/workspace/Edit.mov"),
        "unsupported_locator",
    )


@pytest.mark.parametrize("uri", (None, 123, "" , "   "))
def test_compiler_rejects_invalid_asset_uri_values(uri: object) -> None:
    _assert_invalid_asset(
        _plan_with_uri(uri),
        ProjectDocumentContext(MediaPathFlavor.POSIX, "/workspace/Edit.mov"),
        "locator_invalid",
    )


def test_compiler_rejects_missing_asset_uri() -> None:
    _assert_invalid_asset(
        _plan_with_uri("ignored", include_uri=False),
        ProjectDocumentContext(MediaPathFlavor.POSIX, "/workspace/Edit.mov"),
        "locator_invalid",
    )


def test_compiler_rejects_invalid_context_value_as_structured_asset_error() -> None:
    invalid_context = object.__new__(ProjectDocumentContext)
    object.__setattr__(invalid_context, "path_flavor", MediaPathFlavor.POSIX)
    object.__setattr__(invalid_context, "document_path", "relative/Edit.mov")

    _assert_invalid_asset(
        make_plan(),
        invalid_context,  # type: ignore[arg-type]
        "context_invalid",
    )


@pytest.mark.parametrize(
    ("field", "reason", "expected"),
    (
        ("locator", "document_invalid", "locator_invalid"),
        ("document_path", "semantic_target_invalid", "context_invalid"),
    ),
)
def test_compiler_maps_structured_codec_errors_without_message_parsing(
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    reason: str,
    expected: str,
) -> None:
    simple_plan_module = import_module("movix.compiler.simple_plan")

    def fail(*_args: object, **_kwargs: object) -> object:
        raise MediaLocatorCodecError(
            "message text is not a compiler contract",
            field=field,
            reason=reason,
        )

    monkeypatch.setattr(
        simple_plan_module,
        "decode_local_media_locator",
        fail,
    )
    _assert_invalid_asset(
        make_plan(),
        ProjectDocumentContext(MediaPathFlavor.POSIX, "/workspace/Edit.mov"),
        expected,
    )


def test_compiler_requires_context_and_rejects_wrong_context_type() -> None:
    arguments = {
        "sequence_id": "sequence-main",
        "sequence_name": "Program",
        "program_settings": _settings(),
    }
    with pytest.raises(TypeError):
        compile_simple_plan(make_plan(), **arguments)
    with pytest.raises(TypeError):
        compile_simple_plan(
            make_plan(),
            **arguments,
            project_document_context=object(),
        )


def test_compiler_does_not_read_cwd_or_filesystem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("cwd or filesystem access is forbidden")

    monkeypatch.setattr(os, "getcwd", fail)
    monkeypatch.setattr(os, "stat", fail)
    monkeypatch.setattr(Path, "cwd", fail)
    monkeypatch.setattr(Path, "resolve", fail)
    monkeypatch.setattr(Path, "exists", fail)
    monkeypatch.setattr(Path, "is_absolute", fail)

    project = _compile(
        _plan_with_uri("media/clip.mov"),
        ProjectDocumentContext(MediaPathFlavor.POSIX, "/workspace/Edit.mov"),
    )
    assert (
        project.get_asset("asset-camera-a")
        .semantic_media_target.normalized_absolute_path
        == "/workspace/media/clip.mov"
    )


def test_compiler_does_not_modify_plan_or_context() -> None:
    plan = _plan_with_uri("../media/clip.mov")
    original_plan = deepcopy(plan)
    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/workspace/project/Edit.mov"
    )
    original_context = (context.path_flavor, context.document_path)

    _compile(plan, context)

    assert plan == original_plan
    assert (context.path_flavor, context.document_path) == original_context


def test_unsupported_locator_is_rejected_before_project_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    simple_plan_module = import_module("movix.compiler.simple_plan")

    def fail_project(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("Project construction must not begin")

    monkeypatch.setattr(simple_plan_module, "Project", fail_project)

    _assert_invalid_asset(
        _plan_with_uri("s3://bucket/clip.mov"),
        ProjectDocumentContext(MediaPathFlavor.POSIX, "/workspace/Edit.mov"),
        "unsupported_locator",
    )
