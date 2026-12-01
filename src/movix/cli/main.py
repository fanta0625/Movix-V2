"""Headless ``movix`` command line surface.

One invocation produces exactly one result: a single UTF-8 JSON document on
stdout with ``--json`` (or a short human summary without it). Progress and
diagnostics go to stderr, and the exit code distinguishes success (``0``),
parameter errors (``2``), operation failures (``1``) and cancellation (``130``).
"""

from __future__ import annotations

import json
import sys
from fractions import Fraction
from pathlib import Path
from threading import Event
from typing import Sequence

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
    ExportRequest,
    InspectRequest,
    MoveClipOperation,
    PreviewFrameRequest,
    SplitClipOperation,
    TrimClipOperation,
    ValidateRequest,
)

COMMANDS: tuple[str, ...] = (
    "inspect",
    "validate",
    "edit",
    "preview",
    "export",
    "operations",
    "mcp",
)
GLOBAL_HEADLESS_OPTIONS = frozenset({"--json", "--version", "--help", "-h"})

_USAGE = """usage: movix [--json] <command> [...]

  movix [--debug] [PROJECT]        open the desktop editor
  movix -- PROJECT                 open a Project whose path is a command name

headless commands:
  inspect PROJECT                  tracks, Clip IDs, edit rate and Clip ranges
  validate PROJECT                 structural check plus media/export preflight
  edit PROJECT --out PATH          apply operations in one transaction and save
  preview PROJECT --frame N        render one Timeline frame to a PNG file
  export PROJECT --out PATH.mp4    export through the Program/Preflight stack
  operations                       list the supported edit operations
  mcp serve                        serve MCP tools over stdin/stdout

global options:
  --json                           print one structured JSON result on stdout
  --version                        print the Movix version
"""


def is_headless_command(value: str) -> bool:
    return value in COMMANDS


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:]) if argv is None else list(argv)
    json_output = "--json" in arguments
    command = _first_command(arguments)
    try:
        payload = _dispatch(arguments)
    except UsageError as error:
        _report_failure(json_output, command, error.to_failure(), usage=True)
        return int(CliExitCode.USAGE)
    except OperationFailure as failure:
        _report_failure(json_output, command, failure, usage=False)
        return int(
            CliExitCode.CANCELLED
            if failure.code == "export_cancelled"
            else CliExitCode.FAILURE
        )
    except KeyboardInterrupt:
        _report_failure(
            json_output,
            command,
            OperationFailure("cancelled", "The operation was cancelled"),
            usage=False,
        )
        return int(CliExitCode.CANCELLED)
    if payload is None:
        return int(CliExitCode.SUCCESS)
    _report_success(json_output, command, payload)
    return int(CliExitCode.SUCCESS)


def _dispatch(arguments: Sequence[str]) -> dict[str, object] | None:
    remaining = [argument for argument in arguments if argument != "--json"]
    if "--debug" in remaining:
        raise UsageError(
            "--debug applies to the desktop editor, not to headless commands",
            code="debug_not_supported",
        )
    if not remaining:
        raise UsageError("A command is required", code="command_missing")
    if remaining[0] in {"--version"}:
        from movix import __version__

        return {"version": __version__}
    if remaining[0] in {"--help", "-h"}:
        sys.stdout.write(_USAGE)
        return None
    command, rest = remaining[0], list(remaining[1:])
    if command not in COMMANDS:
        raise UsageError(
            f"Unknown command: {command}",
            code="unknown_command",
        )
    if command == "inspect":
        return _inspect(rest)
    if command == "validate":
        return _validate(rest)
    if command == "edit":
        return _edit(rest)
    if command == "preview":
        return _preview(rest)
    if command == "export":
        return _export(rest)
    if command == "operations":
        _require_no_arguments(command, rest)
        return {"operations": [dict(item) for item in operation_catalog()]}
    return _mcp(rest)


def _inspect(arguments: Sequence[str]) -> dict[str, object]:
    positional, options = _split(arguments, allowed_options=set())
    if len(positional) != 1:
        raise UsageError("inspect requires exactly one PROJECT path")
    _require_no_options("inspect", options)
    return inspect_project(InspectRequest(_path(positional[0]))).to_json()


def _validate(arguments: Sequence[str]) -> dict[str, object]:
    positional, options = _split(
        arguments,
        allowed_options={"--no-media", "--export-target"},
    )
    if len(positional) != 1:
        raise UsageError("validate requires exactly one PROJECT path")
    export_target = options.get("--export-target")
    return validate_project(
        ValidateRequest(
            _path(positional[0]),
            check_media="--no-media" not in options,
            export_target=(
                None if export_target is None else _path(_single(export_target))
            ),
        )
    ).to_json()


def _edit(arguments: Sequence[str]) -> dict[str, object]:
    positional, options = _split(
        arguments,
        allowed_options={"--out", "--replace", "--operations", "--op"},
    )
    if len(positional) != 1:
        raise UsageError("edit requires exactly one PROJECT path")
    output = options.get("--out")
    if output is None:
        raise UsageError("edit requires --out PATH")
    operations = _edit_operations(options)
    return edit_project(
        EditRequest(
            _path(positional[0]),
            _path(_single(output)),
            operations=operations,
            replace_existing="--replace" in options,
        )
    ).to_json()


def _preview(arguments: Sequence[str]) -> dict[str, object]:
    positional, options = _split(
        arguments,
        allowed_options={"--frame", "--out", "--replace"},
    )
    if len(positional) != 1:
        raise UsageError("preview requires exactly one PROJECT path")
    frame = options.get("--frame")
    if frame is None:
        raise UsageError("preview requires --frame N")
    output = options.get("--out")
    if output is None:
        raise UsageError("preview requires --out PATH.png")
    return preview_frame(
        PreviewFrameRequest(
            _path(positional[0]),
            _frame_value(_single(frame)),
            _path(_single(output)),
            replace_existing="--replace" in options,
        )
    ).to_json()


def _export(arguments: Sequence[str]) -> dict[str, object]:
    positional, options = _split(
        arguments,
        allowed_options={
            "--out",
            "--start-frame",
            "--end-frame",
            "--replace",
            "--timeout",
        },
    )
    if len(positional) != 1:
        raise UsageError("export requires exactly one PROJECT path")
    output = options.get("--out")
    if output is None:
        raise UsageError("export requires --out PATH.mp4")
    start = options.get("--start-frame")
    end = options.get("--end-frame")
    timeout = options.get("--timeout")
    cancel = Event()
    try:
        result = export_video(
            ExportRequest(
                _path(positional[0]),
                _path(_single(output)),
                start_frame=None if start is None else _frame_value(_single(start)),
                end_frame=None if end is None else _frame_value(_single(end)),
                replace_existing="--replace" in options,
                timeout_seconds=(
                    900.0 if timeout is None else float(_single(timeout))
                ),
            ),
            cancel=cancel,
        )
    except KeyboardInterrupt:
        cancel.set()
        raise
    return result.to_json()


def _mcp(arguments: Sequence[str]) -> dict[str, object] | None:
    if list(arguments) != ["serve"]:
        raise UsageError("mcp requires the single subcommand 'serve'")
    from .mcp import serve_stdio

    return serve_stdio()


# --------------------------------------------------------------------------
# argument helpers
# --------------------------------------------------------------------------


def _first_command(arguments: Sequence[str]) -> str | None:
    for argument in arguments:
        if argument.startswith("-"):
            continue
        return argument
    return None


def _split(
    arguments: Sequence[str],
    *,
    allowed_options: set[str],
) -> tuple[list[str], dict[str, list[str]]]:
    positional: list[str] = []
    options: dict[str, list[str]] = {}
    index = 0
    values = list(arguments)
    while index < len(values):
        argument = values[index]
        if argument == "--":
            positional.extend(values[index + 1 :])
            break
        if argument.startswith("--"):
            if argument not in allowed_options:
                raise UsageError(
                    f"Unknown option: {argument}",
                    code="unknown_option",
                )
            if argument in _FLAG_OPTIONS:
                options.setdefault(argument, []).append("true")
                index += 1
                continue
            if index + 1 >= len(values):
                raise UsageError(
                    f"Option {argument} requires a value",
                    code="missing_option_value",
                )
            options.setdefault(argument, []).append(values[index + 1])
            index += 2
            continue
        positional.append(argument)
        index += 1
    return positional, options


_FLAG_OPTIONS = frozenset({"--replace", "--no-media"})


def _single(values: list[str]) -> str:
    if len(values) != 1:
        raise UsageError("An option was given more than once")
    return values[0]


def _require_no_arguments(command: str, rest: Sequence[str]) -> None:
    if rest:
        raise UsageError(f"{command} does not take arguments")


def _require_no_options(command: str, options: dict[str, list[str]]) -> None:
    if options:
        raise UsageError(
            f"{command} does not accept {sorted(options)[0]}",
            code="unknown_option",
        )


def _path(value: str) -> Path:
    if not value or not value.strip():
        raise UsageError("A non-empty path is required")
    return Path(value)


def _frame_value(value: str) -> int:
    try:
        parsed = int(value, 10)
    except (TypeError, ValueError):
        raise UsageError(
            f"A frame number must be an integer: {value!r}",
            code="invalid_frame",
        ) from None
    if parsed < 0:
        raise UsageError(
            "A frame number must not be negative",
            code="invalid_frame",
        )
    return parsed


def _edit_operations(options: dict[str, list[str]]) -> tuple[EditOperation, ...]:
    payloads: list[object] = []
    for value in options.get("--operations", []):
        payloads.extend(_read_operations_document(value))
    for value in options.get("--op", []):
        payloads.append(_decode_json(value, "--op"))
    return _edit_operations_payload(payloads)


def _edit_operations_payload(
    payloads: Sequence[object],
) -> tuple[EditOperation, ...]:
    """Turn decoded JSON operation objects into validated typed operations."""

    operations: list[EditOperation] = []
    for index, payload in enumerate(payloads):
        if not isinstance(payload, dict):
            raise UsageError(
                f"Operation {index} must be a JSON object",
                code="invalid_operation",
            )
        try:
            operations.append(_operation_from_payload(payload))
        except (TypeError, ValueError) as error:
            raise UsageError(
                f"Operation {index} is invalid: {error}",
                code="invalid_operation",
            ) from None
    return tuple(operations)


def _read_operations_document(value: str) -> list[object]:
    if value == "-":
        document = _decode_json(sys.stdin.read(), "stdin")
    else:
        try:
            text = Path(value).read_text(encoding="utf-8")
        except OSError as error:
            raise UsageError(
                f"The operations file could not be read: {error}",
                code="operations_file_unreadable",
            ) from None
        document = _decode_json(text, value)
    if isinstance(document, dict):
        document = document.get("operations", document)
    if not isinstance(document, list):
        raise UsageError(
            "An operations document must be a JSON array",
            code="invalid_operation",
        )
    return list(document)


def _decode_json(text: str, origin: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise UsageError(
            f"The JSON document from {origin} is invalid: {error}",
            code="invalid_json",
        ) from None


def _operation_from_payload(payload: dict[str, object]) -> EditOperation:
    kind = payload.get("kind")
    if not isinstance(kind, str):
        raise ValueError("kind must be a string")
    if kind == "split_clip":
        return SplitClipOperation(
            _string(payload, "clip_id"),
            _integer(payload, "timeline_frame"),
        )
    if kind == "trim_clip":
        return TrimClipOperation(
            _string(payload, "clip_id"),
            _optional_integer(payload, "timeline_start_frame"),
            _optional_integer(payload, "timeline_end_frame"),
        )
    if kind == "move_clip":
        return MoveClipOperation(
            _string(payload, "clip_id"),
            _string(payload, "track_id"),
            _integer(payload, "timeline_frame"),
        )
    if kind == "add_cross_dissolve":
        return AddCrossDissolveOperation(
            _string(payload, "left_clip_id"),
            _string(payload, "right_clip_id"),
            _integer(payload, "duration_frames"),
            alignment=str(payload.get("alignment", "center")),
            offset_frames=_optional_integer(payload, "offset_frames") or 0,
        )
    if kind == "add_clip_effect":
        return AddClipEffectOperation(
            _string(payload, "clip_id"),
            _fraction(payload.get("radius", 0), "radius"),
            _optional_integer(payload, "active_start_frame"),
            _optional_integer(payload, "active_end_frame"),
        )
    raise ValueError(f"unsupported operation kind {kind!r}")


def _string(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _integer(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    return value


def _optional_integer(payload: dict[str, object], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer or null")
    return value


def _fraction(value: object, field_name: str) -> Fraction:
    if isinstance(value, dict):
        try:
            numerator = value["numerator"]
            denominator = value["denominator"]
        except KeyError:
            raise ValueError(
                f"{field_name} must provide numerator and denominator"
            ) from None
        return Fraction(int(numerator), int(denominator))
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an exact value")
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        return Fraction(str(value))
    if isinstance(value, str):
        try:
            return Fraction(value)
        except (TypeError, ValueError):
            raise ValueError(
                f"{field_name} must be an exact fraction string"
            ) from None
    raise ValueError(f"{field_name} must be an exact fraction value")


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------


def _report_success(
    json_output: bool,
    command: str | None,
    payload: dict[str, object],
) -> None:
    if json_output:
        _write_stdout(
            json.dumps(
                {"ok": True, "command": command, "result": payload},
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
        return
    _write_stdout(_human_summary(payload) + "\n")


def _report_failure(
    json_output: bool,
    command: str | None,
    failure: OperationFailure,
    *,
    usage: bool,
) -> None:
    if json_output:
        _write_stdout(
            json.dumps(
                {
                    "ok": False,
                    "command": command,
                    "error": failure.to_json(),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
    else:
        suffix = _USAGE if usage else ""
        _write_stderr(f"{failure.code}: {failure.message}\n{suffix}")


def _human_summary(payload: dict[str, object]) -> str:
    if "project" in payload and "tracks" in payload:
        project = payload["project"]
        assert isinstance(project, dict)
        lines = [
            f"project {project.get('project_id')} {project.get('name')!r} "
            f"({project.get('path')})",
            f"edit rate {project.get('edit_rate')} canvas {project.get('canvas')} "
            f"duration_frames {project.get('duration_frames')}",
        ]
        tracks = payload["tracks"]
        assert isinstance(tracks, list)
        for track in tracks:
            assert isinstance(track, dict)
            lines.append(
                f"track {track.get('track_id')} {track.get('name')!r} "
                f"[{track.get('kind')}]"
            )
            clips = track.get("clips", [])
            assert isinstance(clips, list)
            for clip in clips:
                assert isinstance(clip, dict)
                lines.append(
                    f"  clip {clip.get('clip_id')} {clip.get('name')!r} "
                    f"start={clip.get('timeline_start_frame')} "
                    f"end={clip.get('timeline_end_frame')}"
                )
        return "\n".join(lines)
    if "ok" in payload and "structural" in payload:
        state = "ok" if payload.get("ok") else "issues"
        return f"validation {state}: {json.dumps(payload, sort_keys=True)}"
    if "operations" in payload:
        kinds = [
            item.get("kind")
            for item in payload["operations"]  # type: ignore[union-attr]
        ]
        return "operations: " + ", ".join(str(kind) for kind in kinds)
    if "output_path" in payload:
        return f"wrote {payload['output_path']}"
    if "version" in payload:
        return str(payload["version"])
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _write_stdout(text: str) -> None:
    _write_utf8(sys.stdout, text)


def _write_utf8(stream: object, text: str) -> None:
    """Write UTF-8 bytes so the console code page never rewrites the result."""

    if stream is None:
        return
    buffer = getattr(stream, "buffer", None)
    payload = text.encode("utf-8")
    if buffer is not None:
        buffer.write(payload)
        buffer.flush()
        return
    stream.write(text)
    stream.flush()


def _write_stderr(text: str) -> None:
    stream = sys.stderr
    if stream is None:
        return
    stream.write(text)
    stream.flush()


__all__ = (
    "COMMANDS",
    "GLOBAL_HEADLESS_OPTIONS",
    "is_headless_command",
    "main",
)
