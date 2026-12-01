"""Headless Movix editing surface: one typed service for CLI and MCP.

The package is an application composition leaf. It consumes the existing
production owners (Workspace lifecycle, ``ProjectSession`` editing transaction,
Program semantics, media decode/compositing, Preflight and Export) and owns no
Project format, editing rule, writer or renderer of its own. It is only reached
from ``movix.application_entry`` for headless invocations and never from the Qt
composition root.
"""

from ._operations import (
    edit_project,
    export_video,
    inspect_project,
    operation_catalog,
    preview_frame,
    validate_project,
)
from .errors import CliExitCode, OperationFailure, UsageError
from .models import (
    AddClipEffectOperation,
    AddCrossDissolveOperation,
    EditOperation,
    EditRequest,
    EditResult,
    ExportRequest,
    ExportResult,
    InspectRequest,
    InspectResult,
    MoveClipOperation,
    PreviewFrameRequest,
    PreviewFrameResult,
    SplitClipOperation,
    TrimClipOperation,
    ValidateRequest,
    ValidateResult,
)

__all__ = (
    "AddClipEffectOperation",
    "AddCrossDissolveOperation",
    "CliExitCode",
    "EditOperation",
    "EditRequest",
    "EditResult",
    "ExportRequest",
    "ExportResult",
    "InspectRequest",
    "InspectResult",
    "MoveClipOperation",
    "OperationFailure",
    "PreviewFrameRequest",
    "PreviewFrameResult",
    "SplitClipOperation",
    "TrimClipOperation",
    "UsageError",
    "ValidateRequest",
    "ValidateResult",
    "edit_project",
    "export_video",
    "inspect_project",
    "operation_catalog",
    "preview_frame",
    "validate_project",
)
