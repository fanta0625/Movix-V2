"""Local stdio MCP server exposing the same headless operations as the CLI.

The transport is newline-delimited JSON-RPC 2.0: every line on stdin is one
request and every reply is exactly one line on stdout. stdout carries protocol
messages only, so a client can pipe the process without parsing logs; anything
that is not a protocol reply goes to stderr.
"""

from __future__ import annotations

import json
import sys
from typing import Callable, Mapping, Sequence

from ._operations import (
    edit_project,
    export_video,
    inspect_project,
    operation_catalog,
    preview_frame,
    validate_project,
)
from .errors import OperationFailure, UsageError
from .main import _edit_operations_payload
from .models import (
    EditRequest,
    ExportRequest,
    InspectRequest,
    PreviewFrameRequest,
    ValidateRequest,
)

PROTOCOL_VERSION = "2024-11-05"
JSONRPC_VERSION = "2.0"
SERVER_NAME = "movix"
SERVER_VERSION = "0.1.0"

_TOOL_DEFINITIONS: tuple[dict[str, object], ...] = (
    {
        "name": "movix_operations",
        "description": (
            "List the supported headless edit operations and their parameters."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "movix_project_inspect",
        "description": (
            "Inspect a Movix Project: edit rate, canvas, duration, Tracks, Clip "
            "IDs, Clip timeline frame ranges, Elements, effects and transitions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string"}},
            "required": ["project"],
            "additionalProperties": False,
        },
    },
    {
        "name": "movix_project_validate",
        "description": (
            "Validate one Project. Structural issues, media availability and an "
            "optional export target are reported in separate sections."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "check_media": {"type": "boolean"},
                "export_target": {"type": "string"},
            },
            "required": ["project"],
            "additionalProperties": False,
        },
    },
    {
        "name": "movix_timeline_edit",
        "description": (
            "Apply one ordered batch of Timeline operations in a single "
            "transaction and save the result to a new Project file. A failure "
            "reports the failing step and leaves both the source Project and the "
            "output path untouched."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "output": {"type": "string"},
                "operations": {
                    "type": "array",
                    "items": {"type": "object"},
                },
                "replace": {"type": "boolean"},
            },
            "required": ["project", "output"],
            "additionalProperties": False,
        },
    },
    {
        "name": "movix_preview_frame",
        "description": (
            "Render one Timeline frame through the Program semantics and the "
            "shared compositor, writing a PNG file."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "timeline_frame": {"type": "integer", "minimum": 0},
                "output": {"type": "string"},
                "replace": {"type": "boolean"},
            },
            "required": ["project", "timeline_frame", "output"],
            "additionalProperties": False,
        },
    },
    {
        "name": "movix_export_video",
        "description": (
            "Export a Project (or an explicit frame range) through the existing "
            "Program, Preflight and Export stack and return the final artifact "
            "path once the job reaches a terminal state."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "output": {"type": "string"},
                "start_frame": {"type": "integer", "minimum": 0},
                "end_frame": {"type": "integer", "minimum": 1},
                "replace": {"type": "boolean"},
            },
            "required": ["project", "output"],
            "additionalProperties": False,
        },
    },
)


def serve_stdio(
    *,
    stdin: object | None = None,
    stdout: object | None = None,
) -> dict[str, object] | None:
    """Serve MCP requests until stdin closes; stdout stays protocol-only."""

    input_stream = sys.stdin if stdin is None else stdin
    output_stream = sys.stdout if stdout is None else stdout
    if input_stream is None or output_stream is None:
        raise UsageError(
            "mcp serve requires writable standard streams",
            code="mcp_stdio_unavailable",
        )
    # Protocol bytes are UTF-8 and newline-delimited regardless of the local
    # console code page, so stdin/stdout are handled as byte streams.
    binary_input = getattr(input_stream, "buffer", input_stream)
    binary_output = getattr(output_stream, "buffer", output_stream)
    while True:
        raw = binary_input.readline()
        if not raw:
            return None
        reply = _reply_for_line(raw)
        if reply is None:
            continue
        binary_output.write(_encode_reply(reply))
        flush = getattr(binary_output, "flush", None)
        if flush is not None:
            flush()
    return None


def _encode_reply(reply: dict[str, object]) -> bytes:
    """Encode one reply as UTF-8, never letting encoding end the session.

    A JSON value can be decoded into text this process cannot encode again (an
    escaped lone surrogate), and a pathological identifier can make the JSON
    writer itself raise. Such a reply is replaced by a small, always encodable
    JSON-RPC error: ``-32603`` keeps an encodable request id when only the
    payload was unrepresentable, while an unrepresentable id becomes the
    ``-32600`` invalid-request answer with a null id.
    """

    try:
        return _encode_json(reply)
    except (UnicodeEncodeError, TypeError, ValueError):
        request_id = reply.get("id")
        if _valid_id(request_id) and _id_is_encodable(request_id):
            fallback = _error(request_id, -32603, "Internal error")
        else:
            fallback = _error(None, -32600, "Invalid Request")
        try:
            return _encode_json(fallback)
        except (UnicodeEncodeError, TypeError, ValueError):
            return (
                b'{"error": {"code": -32600, "message": "Invalid Request"}, '
                b'"id": null, "jsonrpc": "2.0"}\n'
            )


def _encode_json(reply: dict[str, object]) -> bytes:
    return (
        json.dumps(reply, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode("utf-8")


def _id_is_encodable(request_id: object) -> bool:
    if isinstance(request_id, str):
        try:
            request_id.encode("utf-8")
        except UnicodeEncodeError:
            return False
    return True


def _reply_for_line(raw: object) -> dict[str, object] | None:
    """Decode one protocol line and answer it, keeping parse errors distinct.

    A line that is not UTF-8 or not JSON is a JSON-RPC parse error (``-32700``)
    with a null id; a decoded value that is not a valid Request object is an
    invalid request (``-32600``). Neither case may consume the stream or end the
    session, so a client can correct itself and keep calling tools.
    """

    if isinstance(raw, bytes):
        try:
            line = raw.decode("utf-8")
        except UnicodeDecodeError:
            return _error(None, -32700, "Parse error")
    else:
        line = raw
    try:
        message = json.loads(line)
    except (TypeError, ValueError):
        # JSONDecodeError is a ValueError; the integer-conversion limit raises a
        # plain ValueError, and both mean this line could not be decoded.
        return _error(None, -32700, "Parse error")
    return handle_message(message)


def handle_message(message: object) -> dict[str, object] | None:
    """Return one JSON-RPC reply, or ``None`` for notifications.

    The transport version field is validated for every message. Notifications
    (messages without an id) are never answered, including invalid ones, because
    JSON-RPC has no reply channel for them.
    """

    if not isinstance(message, Mapping):
        return _error(None, -32600, "Invalid Request")
    has_id = "id" in message
    request_id = message.get("id")
    method = message.get("method")
    if (
        message.get("jsonrpc") != JSONRPC_VERSION
        or not isinstance(method, str)
        or (has_id and not _valid_id(request_id))
    ):
        if not has_id:
            return None
        return _error(
            request_id if _valid_id(request_id) else None,
            -32600,
            "Invalid Request",
        )
    params = message.get("params")
    if not has_id:
        # Notifications (for example notifications/initialized) never reply.
        return None
    if method == "initialize":
        return _result(
            request_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": list(_TOOL_DEFINITIONS)})
    if method == "tools/call":
        return _call_tool(request_id, params)
    return _error(request_id, -32601, f"Method not found: {method}")


def _call_tool(
    request_id: object,
    params: object,
) -> dict[str, object]:
    if not isinstance(params, Mapping):
        return _error(request_id, -32602, "Tool parameters must be an object")
    name = params.get("name")
    arguments = params.get("arguments") or {}
    if not isinstance(name, str) or not name:
        return _error(request_id, -32602, "A tool name is required")
    if not isinstance(arguments, Mapping):
        return _error(request_id, -32602, "Tool arguments must be an object")
    handler = _TOOL_HANDLERS.get(name)
    if handler is None:
        return _error(request_id, -32602, f"Unknown tool: {name}")
    try:
        payload = handler(arguments)
    except UsageError as error:
        return _tool_payload(request_id, error.to_failure(), failed=True)
    except OperationFailure as failure:
        return _tool_payload(request_id, failure, failed=True)
    return _tool_payload(request_id, payload, failed=False)


def _tool_payload(
    request_id: object,
    payload: object,
    *,
    failed: bool,
) -> dict[str, object]:
    if isinstance(payload, OperationFailure):
        document: object = payload.to_json()
    else:
        document = payload
    return _result(
        request_id,
        {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        document, ensure_ascii=False, sort_keys=True
                    ),
                }
            ],
            "isError": failed,
        },
    )


def _arguments(
    arguments: Mapping[str, object],
    required: Sequence[str],
    optional: Sequence[str] = (),
) -> dict[str, object]:
    unknown = set(arguments) - set(required) - set(optional)
    if unknown:
        raise UsageError(
            f"Unknown tool arguments: {sorted(unknown)}",
            code="invalid_arguments",
        )
    missing = [name for name in required if name not in arguments]
    if missing:
        raise UsageError(
            f"Missing tool arguments: {missing}",
            code="invalid_arguments",
        )
    return dict(arguments)


def _string(arguments: Mapping[str, object], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value:
        raise UsageError(f"{key} must be a non-empty string", code="invalid_arguments")
    return value


def _integer(arguments: Mapping[str, object], key: str) -> int:
    value = arguments.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise UsageError(f"{key} must be an integer", code="invalid_arguments")
    return value


def _boolean(arguments: Mapping[str, object], key: str) -> bool:
    value = arguments.get(key)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise UsageError(f"{key} must be a boolean", code="invalid_arguments")
    return value


def _tool_operations(arguments: Mapping[str, object]) -> dict[str, object]:
    _arguments(arguments, required=())
    return {"operations": [dict(item) for item in operation_catalog()]}


def _tool_inspect(arguments: Mapping[str, object]) -> dict[str, object]:
    values = _arguments(arguments, required=("project",))
    return inspect_project(InspectRequest(_path(values["project"]))).to_json()


def _tool_validate(arguments: Mapping[str, object]) -> dict[str, object]:
    values = _arguments(
        arguments,
        required=("project",),
        optional=("check_media", "export_target"),
    )
    export_target = values.get("export_target")
    return validate_project(
        ValidateRequest(
            _path(values["project"]),
            check_media=(
                True
                if "check_media" not in values
                else _boolean(values, "check_media")
            ),
            export_target=(
                None if export_target is None else _path(export_target)
            ),
        )
    ).to_json()


def _tool_edit(arguments: Mapping[str, object]) -> dict[str, object]:
    values = _arguments(
        arguments,
        required=("project", "output"),
        optional=("operations", "replace"),
    )
    payload = values.get("operations", [])
    if not isinstance(payload, list):
        raise UsageError("operations must be an array", code="invalid_arguments")
    return edit_project(
        EditRequest(
            _path(values["project"]),
            _path(values["output"]),
            operations=_edit_operations_payload(payload),
            replace_existing=_boolean(values, "replace"),
        )
    ).to_json()


def _tool_preview(arguments: Mapping[str, object]) -> dict[str, object]:
    values = _arguments(
        arguments,
        required=("project", "timeline_frame", "output"),
        optional=("replace",),
    )
    return preview_frame(
        PreviewFrameRequest(
            _path(values["project"]),
            _integer(values, "timeline_frame"),
            _path(values["output"]),
            replace_existing=_boolean(values, "replace"),
        )
    ).to_json()


def _tool_export(arguments: Mapping[str, object]) -> dict[str, object]:
    values = _arguments(
        arguments,
        required=("project", "output"),
        optional=("start_frame", "end_frame", "replace"),
    )
    start = values.get("start_frame")
    end = values.get("end_frame")
    return export_video(
        ExportRequest(
            _path(values["project"]),
            _path(values["output"]),
            start_frame=None if start is None else _integer(values, "start_frame"),
            end_frame=None if end is None else _integer(values, "end_frame"),
            replace_existing=_boolean(values, "replace"),
        )
    ).to_json()


def _path(value: object):
    from pathlib import Path

    if not isinstance(value, str) or not value.strip():
        raise UsageError("A non-empty path is required", code="invalid_arguments")
    return Path(value)


_TOOL_HANDLERS: dict[str, Callable[[Mapping[str, object]], dict[str, object]]] = {
    "movix_operations": _tool_operations,
    "movix_project_inspect": _tool_inspect,
    "movix_project_validate": _tool_validate,
    "movix_timeline_edit": _tool_edit,
    "movix_preview_frame": _tool_preview,
    "movix_export_video": _tool_export,
}


def _valid_id(value: object) -> bool:
    """Accept only the JSON-RPC id shapes this server can echo back.

    A string carrying an escaped lone surrogate decodes fine but cannot be
    encoded to UTF-8, so echoing it would break the response boundary; it is
    rejected as an invalid request instead.
    """

    if value is None:
        return True
    if isinstance(value, str):
        return _id_is_encodable(value)
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _result(request_id: object, result: object) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: object, code: int, message: str) -> dict[str, object]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


__all__ = (
    "PROTOCOL_VERSION",
    "SERVER_NAME",
    "PROTOCOL_VERSION",
    "handle_message",
    "serve_stdio",
)
