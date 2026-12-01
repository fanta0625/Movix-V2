"""Local stdio MCP server: protocol boundary and end-to-end tool calls."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from movix.cli.mcp import _encode_reply, _reply_for_line, handle_message
from tests.cli import support


def _movix_executable() -> str:
    executable = shutil.which("movix")
    if executable is None:
        pytest.skip("the installed movix console script is not on PATH")
    return executable


class _McpClient:
    def __init__(self, executable: str) -> None:
        self._process = subprocess.Popen(
            [executable, "mcp", "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self._next_id = 0

    def request(self, method: str, params: object | None = None) -> dict:
        self._next_id += 1
        payload: dict[str, object] = {
            "jsonrpc": "2.0",
            "id": self._next_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        return self._send(payload)

    @property
    def next_id(self) -> int:
        return self._next_id

    def send_line(self, text: str) -> str:
        assert self._process.stdin is not None
        assert self._process.stdout is not None
        self._process.stdin.write(text + "\n")
        self._process.stdin.flush()
        line = self._process.stdout.readline()
        assert line, "the MCP server closed stdout"
        return line

    def close_and_drain(self) -> tuple[int, list[str], str]:
        """Close stdin, wait for exit and return every line left on stdout."""

        assert self._process.stdin is not None
        assert self._process.stdout is not None
        self._process.stdin.close()
        code = self._process.wait(timeout=600)
        pending = [
            line
            for line in self._process.stdout.read().splitlines()
            if line.strip()
        ]
        assert self._process.stderr is not None
        return code, pending, self._process.stderr.read()

    def notify(self, method: str, params: object | None = None) -> None:
        payload: dict[str, object] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        assert self._process.stdin is not None
        self._process.stdin.write(json.dumps(payload) + "\n")
        self._process.stdin.flush()

    def _send(self, payload: dict[str, object]) -> dict:
        assert self._process.stdin is not None
        assert self._process.stdout is not None
        self._process.stdin.write(json.dumps(payload) + "\n")
        self._process.stdin.flush()
        line = self._process.stdout.readline()
        assert line, "the MCP server closed stdout"
        return json.loads(line)

    def call(self, name: str, arguments: dict[str, object]) -> dict:
        reply = self.request(
            "tools/call", {"name": name, "arguments": arguments}
        )
        assert "result" in reply, reply
        return reply["result"]

    def close(self) -> tuple[int, str]:
        assert self._process.stdin is not None
        self._process.stdin.close()
        code = self._process.wait(timeout=600)
        assert self._process.stderr is not None
        return code, self._process.stderr.read()


def test_initialize_and_tool_discovery_over_a_real_stdio_subprocess() -> None:
    client = _McpClient(_movix_executable())
    try:
        initialized = client.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "0"},
            },
        )
        assert initialized["result"]["capabilities"] == {"tools": {}}
        assert initialized["result"]["serverInfo"]["name"] == "movix"

        client.notify("notifications/initialized")
        listed = client.request("tools/list")
        tools = {tool["name"]: tool for tool in listed["result"]["tools"]}
        assert set(tools) == {
            "movix_operations",
            "movix_project_inspect",
            "movix_project_validate",
            "movix_timeline_edit",
            "movix_preview_frame",
            "movix_export_video",
        }
        schema = tools["movix_timeline_edit"]["inputSchema"]
        assert schema["required"] == ["project", "output"]
        assert schema["properties"]["operations"]["type"] == "array"
        assert (
            tools["movix_project_inspect"]["inputSchema"]["required"]
            == ["project"]
        )
    finally:
        code, stderr = client.close()
    assert code == 0
    assert stderr == ""


def test_inspect_and_edit_tools_round_trip_through_stdio(tmp_path: Path) -> None:
    project = support.build_two_clip_project(tmp_path / "p")
    output = tmp_path / "输出 目录" / "mcp 结果.movix"
    output.parent.mkdir()
    client = _McpClient(_movix_executable())
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "0"},
            },
        )
        inspected = client.call("movix_project_inspect", {"project": str(project)})
        assert inspected["isError"] is False
        payload = json.loads(inspected["content"][0]["text"])
        clip_ids = [
            clip["clip_id"] for clip in payload["tracks"][0]["clips"]
        ]
        assert clip_ids == ["clip1", "clip2"]

        edited = client.call(
            "movix_timeline_edit",
            {
                "project": str(project),
                "output": str(output),
                "operations": [
                    {"kind": "split_clip", "clip_id": "clip2", "timeline_frame": 40},
                    {
                        "kind": "add_cross_dissolve",
                        "left_clip_id": "clip1",
                        "right_clip_id": "clip2",
                        "duration_frames": 6,
                    },
                ],
            },
        )
        assert edited["isError"] is False, edited
        result = json.loads(edited["content"][0]["text"])
        assert Path(result["output_path"]) == output.resolve()
        assert output.is_file()

        rejected = client.call(
            "movix_timeline_edit",
            {
                "project": str(project),
                "output": str(tmp_path / "never.movix"),
                "operations": [
                    {
                        "kind": "trim_clip",
                        "clip_id": "missing",
                        "timeline_end_frame": 20,
                    }
                ],
            },
        )
        assert rejected["isError"] is True
        failure = json.loads(rejected["content"][0]["text"])
        assert failure["step"] == 0
        assert failure["operation"] == "trim_clip"
        assert failure["code"]
        assert not (tmp_path / "never.movix").exists()
    finally:
        code, stderr = client.close()
    assert code == 0
    assert stderr == ""


def test_parse_errors_and_invalid_requests_keep_the_stdio_session_alive() -> None:
    client = _McpClient(_movix_executable())
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "0"},
            },
        )

        malformed = json.loads(client.send_line("not json at all"))
        assert malformed == {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32700, "message": "Parse error"},
        }

        wrong_version = json.loads(
            client.send_line(
                json.dumps({"jsonrpc": "1.0", "id": 7, "method": "ping"})
            )
        )
        assert wrong_version["id"] == 7
        assert wrong_version["error"]["code"] == -32600

        missing_version = json.loads(
            client.send_line(json.dumps({"id": 8, "method": "ping"}))
        )
        assert missing_version["id"] == 8
        assert missing_version["error"]["code"] == -32600

        # A valid notification is silent: the next reply must be the ping's.
        client.notify("notifications/initialized")
        after_notification = client.request("ping")
        assert after_notification["id"] == client.next_id
        assert after_notification["result"] == {}

        assert client.request("tools/list")["result"]["tools"]
    finally:
        code, stderr = client.close()
    assert code == 0
    assert stderr == ""


def test_a_failed_tool_keeps_the_session_usable() -> None:
    client = _McpClient(_movix_executable())
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "0"},
            },
        )
        missing = client.call(
            "movix_project_inspect",
            {"project": "does not exist.movix"},
        )
        assert missing["isError"] is True
        failure = json.loads(missing["content"][0]["text"])
        assert failure["code"]
        assert failure["message"]

        assert client.request("ping")["result"] == {}
        listed = client.request("tools/list")
        assert len(listed["result"]["tools"]) == 6
    finally:
        code, stderr = client.close()
    assert code == 0
    assert stderr == ""


def test_reply_decoder_separates_parse_error_from_invalid_request() -> None:
    parse_error = _reply_for_line(b"{not json")
    assert parse_error is not None
    assert parse_error["error"]["code"] == -32700
    assert parse_error["id"] is None

    invalid_utf8 = _reply_for_line(bytes([0xFF, 0xFE]))
    assert invalid_utf8 is not None
    assert invalid_utf8["error"]["code"] == -32700

    invalid_request = _reply_for_line(b'{"jsonrpc": "1.0", "id": 1, "method": "ping"}')
    assert invalid_request is not None
    assert invalid_request["error"]["code"] == -32600
    assert invalid_request["id"] == 1

    notification = _reply_for_line(
        b'{"jsonrpc": "2.0", "method": "notifications/initialized"}'
    )
    assert notification is None


def test_an_uncodable_request_id_is_rejected_and_the_session_survives() -> None:
    surrogate_id_line = (
        '{"jsonrpc": "2.0", "id": "'
        + chr(92)
        + 'ud800", "method": "ping"}'
    )
    client = _McpClient(_movix_executable())
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "0"},
            },
        )

        rejected = json.loads(client.send_line(surrogate_id_line))
        assert rejected == {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid Request"},
        }

        assert client.request("ping")["result"] == {}
        listed = client.request("tools/list")
        assert len(listed["result"]["tools"]) == 6
    finally:
        code, pending, stderr = client.close_and_drain()
    assert code == 0
    assert pending == []
    assert stderr == ""


def test_an_oversized_integer_id_is_a_parse_error_and_the_session_survives() -> None:
    oversized_id_line = (
        '{"jsonrpc": "2.0", "id": ' + "9" * 5000 + ', "method": "ping"}'
    )
    client = _McpClient(_movix_executable())
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "0"},
            },
        )

        rejected = json.loads(client.send_line(oversized_id_line))
        assert rejected == {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32700, "message": "Parse error"},
        }

        assert client.request("ping")["result"] == {}
        listed = client.request("tools/list")
        assert len(listed["result"]["tools"]) == 6
    finally:
        code, pending, stderr = client.close_and_drain()
    assert code == 0
    assert pending == []
    assert stderr == ""


def test_reply_decoder_maps_an_oversized_integer_to_a_parse_error() -> None:
    oversized = (
        b'{"jsonrpc": "2.0", "id": ' + b"9" * 5000 + b', "method": "ping"}'
    )

    reply = _reply_for_line(oversized)

    assert reply is not None
    assert reply["id"] is None
    assert reply["error"] == {"code": -32700, "message": "Parse error"}


def test_a_lone_surrogate_id_is_an_invalid_request_without_echo() -> None:
    reply = handle_message(
        {"jsonrpc": "2.0", "id": "a" + chr(0xD800) + "b", "method": "ping"}
    )

    assert reply == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": -32600, "message": "Invalid Request"},
    }


def test_response_encoding_fallback_always_returns_encodable_json() -> None:
    unencodable_payload = {
        "jsonrpc": "2.0",
        "id": 7,
        "result": {"text": "a" + chr(0xD800) + "b"},
    }
    fallback = _encode_reply(unencodable_payload).decode("utf-8")
    assert json.loads(fallback) == {
        "jsonrpc": "2.0",
        "id": 7,
        "error": {"code": -32603, "message": "Internal error"},
    }

    unencodable_id = {
        "jsonrpc": "2.0",
        "id": "a" + chr(0xD800) + "b",
        "result": {},
    }
    borrowed = _encode_reply(unencodable_id).decode("utf-8")
    assert json.loads(borrowed) == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": -32600, "message": "Invalid Request"},
    }

    assert _encode_reply({"jsonrpc": "2.0", "id": 3, "result": {}}) == (
        b'{"id": 3, "jsonrpc": "2.0", "result": {}}' + bytes([10])
    )


def test_notifications_and_invalid_messages_never_produce_stdout_noise() -> None:
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert handle_message({"jsonrpc": "2.0", "method": "ping"}) is None
    assert handle_message({"jsonrpc": "2.0", "id": 4, "method": "nope"}) == {
        "jsonrpc": "2.0",
        "id": 4,
        "error": {"code": -32601, "message": "Method not found: nope"},
    }
    assert handle_message("not a request")["error"]["code"] == -32600
    unknown_tool = handle_message(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "movix_nope", "arguments": {}},
        }
    )
    assert unknown_tool["error"]["code"] == -32602
    missing_argument = handle_message(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "movix_project_inspect", "arguments": {}},
        }
    )
    assert missing_argument["result"]["isError"] is True
    payload = json.loads(missing_argument["result"]["content"][0]["text"])
    assert payload["code"] == "invalid_arguments"
