"""Codex provider tests against a scripted app server.

No live ChatGPT/Codex account is required: every test drives a fake stdio
transport, which is what keeps this suite runnable in CI.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.core.errors import GenerationError, ValidationError
from app.llm.adapters import ADAPTERS, build_adapter
from app.llm.adapters.codex_app_server import CodexAppServerAdapter
from app.llm.base import GenerationRequest
from app.services import codex_app_server_service as codex

pytestmark = pytest.mark.no_seeded_repo

Handler = Callable[[dict[str, Any], "FakeTransport"], list[dict[str, Any]]]


class FakeTransport:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.sent: list[dict[str, Any]] = []
        self.closed = False
        self._inbox: deque[str] = deque()

    def send(self, message: dict[str, Any]) -> None:
        self.sent.append(message)
        for outgoing in self.handler(message, self):
            self._inbox.append(json.dumps(outgoing))

    def readline(self) -> str:
        if not self._inbox:
            return ""
        return self._inbox.popleft() + "\n"

    def close(self) -> None:
        self.closed = True

    def sent_methods(self) -> list[str]:
        return [m["method"] for m in self.sent if "method" in m]

    def params_for(self, method: str) -> dict[str, Any]:
        return next(m["params"] for m in self.sent if m.get("method") == method)


def _ok(message: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def _client(handler: Handler) -> codex.CodexAppServerClient:
    return codex.CodexAppServerClient(transport=FakeTransport(handler))


def test_connect_performs_the_initialize_handshake() -> None:
    def handler(message, _transport):
        return [_ok(message, {"userAgent": "codex/0.101.0"})]

    client = _client(handler)
    client.connect()

    assert client.initialized is True
    params = client.transport.params_for("initialize")
    assert params["clientInfo"]["name"] == codex.CLIENT_NAME


def test_start_thread_locks_the_turn_to_read_only_with_routed_approvals() -> None:
    def handler(message, _transport):
        return [_ok(message, {"thread": {"id": "th-1"}})]

    client = _client(handler)
    thread_id = client.start_thread(base_instructions="translation policy")

    assert thread_id == "th-1"
    params = client.transport.params_for("thread/start")
    assert params["sandbox"] == "read-only"
    assert params["approvalPolicy"] == "on-request"
    assert params["baseInstructions"] == "translation policy"


def test_run_turn_sends_the_output_schema_and_returns_the_final_message() -> None:
    contract = {"type": "object", "properties": {"candidates": {"type": "array"}}}

    def handler(message, _transport):
        if message.get("method") != "turn/start":
            return [_ok(message, {})]
        return [
            _ok(message, {"turn": {"id": "turn-1"}}),
            {
                "jsonrpc": "2.0",
                "method": "item/completed",
                "params": {"item": {"type": "agentMessage", "text": '{"candidates": []}'}},
            },
            {
                "jsonrpc": "2.0",
                "method": "turn/completed",
                "params": {
                    "threadId": "th-1",
                    "turn": {"id": "turn-1", "status": "completed"},
                    "usage": {"input_tokens": 11},
                },
            },
        ]

    client = _client(handler)
    result = client.run_turn(
        "th-1", "translate", output_schema=contract, model="gpt-5-codex", effort="high"
    )

    assert result["text"] == '{"candidates": []}'
    assert result["turn_id"] == "turn-1"
    assert result["usage"] == {"input_tokens": 11}

    params = client.transport.params_for("turn/start")
    assert params["outputSchema"] == contract
    assert params["model"] == "gpt-5-codex"
    assert params["effort"] == "high"
    assert params["sandboxPolicy"] == {"type": "readOnly"}
    assert params["input"] == [{"type": "text", "text": "translate"}]


def test_default_model_is_the_account_default_read_once() -> None:
    def handler(message, _transport):
        return [
            _ok(
                message,
                {"data": [{"id": "gpt-5.6-sol"}, {"id": "gpt-6-astra", "isDefault": True}]},
            )
        ]

    client = _client(handler)

    assert client.default_model() == "gpt-6-astra"
    assert client.default_model() == "gpt-6-astra"
    assert client.transport.sent_methods().count("model/list") == 1


@pytest.mark.parametrize(
    "approval_method",
    [
        "item/commandExecution/requestApproval",
        "item/fileChange/requestApproval",
        "execCommandApproval",
        "applyPatchApproval",
    ],
)
def test_translation_turn_denies_every_system_change_request(approval_method: str) -> None:
    """FR-7: command execution and file modification are denied and recorded."""

    def handler(message, _transport):
        if message.get("method") == "turn/start":
            return [
                _ok(message, {"turn": {"id": "turn-1"}}),
                {
                    "jsonrpc": "2.0",
                    "id": 9001,
                    "method": approval_method,
                    "params": {"command": ["rm", "-rf", "content"]},
                },
            ]
        # The client's denial response arrives here; only then does the turn end.
        if "result" in message and message.get("id") == 9001:
            return [
                {
                    "jsonrpc": "2.0",
                    "method": "turn/completed",
                    "params": {"threadId": "th-1", "turn": {"id": "turn-1", "status": "completed"}},
                }
            ]
        return [_ok(message, {})]

    client = _client(handler)
    result = client.run_turn("th-1", "translate")

    denial = next(m for m in client.transport.sent if m.get("id") == 9001)
    assert denial["result"] == codex.DENIAL_RESPONSES[approval_method]
    assert [event["method"] for event in client.denied_events] == [approval_method]
    assert result["text"] == ""


def test_turn_surfaces_a_server_error_instead_of_returning_partial_text() -> None:
    def handler(message, _transport):
        if message.get("method") != "turn/start":
            return [_ok(message, {})]
        return [
            _ok(message, {"turn": {"id": "turn-1"}}),
            {
                "jsonrpc": "2.0",
                "method": "error",
                "params": {"error": {"message": "rate limit reached"}, "willRetry": False},
            },
        ]

    client = _client(handler)
    with pytest.raises(GenerationError, match="rate limit reached"):
        client.run_turn("th-1", "translate")


def test_disconnect_mid_turn_is_reported_as_a_generation_error() -> None:
    def handler(message, _transport):
        return (
            [_ok(message, {"turn": {"id": "turn-1"}})]
            if message.get("method") == "turn/start"
            else [_ok(message, {})]
        )

    client = _client(handler)
    with pytest.raises(GenerationError, match="disconnected during turn"):
        client.run_turn("th-1", "translate")


def _completed_turn(message: dict[str, Any], *items: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _ok(message, {"turn": {"id": "turn-1"}}),
        *({"jsonrpc": "2.0", "method": "item/completed", "params": {"item": i}} for i in items),
        {"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"id": "turn-1"}}},
    ]


def test_commentary_between_tool_calls_is_left_out_of_the_answer() -> None:
    def handler(message, _transport):
        if message.get("method") != "turn/start":
            return [_ok(message, {})]
        delta = {"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": "{"}}
        return [
            delta,
            *_completed_turn(
                message,
                {"type": "agentMessage", "phase": "commentary", "text": "I'll read the guidance."},
                {"type": "agentMessage", "phase": "final_answer", "text": '{"candidates": []}'},
            ),
        ]

    client = _client(handler)
    result = client.run_turn("th-1", "translate")

    assert result["text"] == '{"candidates": []}'
    # Streaming fragments are dropped: item/completed already carries the whole text.
    assert "item/agentMessage/delta" not in [n["method"] for n in client.notifications]


def test_a_thread_saved_before_a_restart_is_resumed_before_its_first_turn() -> None:
    def handler(message, _transport):
        if message.get("method") == "thread/start":
            return [_ok(message, {"thread": {"id": "th-new"}})]
        if message.get("method") == "turn/start":
            return _completed_turn(message)
        return [_ok(message, {})]

    client = _client(handler)
    client.run_turn(client.start_thread(), "translate")
    client.run_turn("th-saved", "translate")
    client.run_turn("th-saved", "translate")

    assert client.transport.sent_methods() == [
        "thread/start",
        "turn/start",
        "thread/resume",
        "turn/start",
        "turn/start",
    ]
    assert client.transport.params_for("thread/resume") == {"threadId": "th-saved"}


class BlockingTransport:
    """A live-like server: reads block, and the turn ends only when the test says so."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.inbox: queue.Queue[str] = queue.Queue()

    def push(self, message: dict[str, Any]) -> None:
        self.inbox.put(json.dumps(message) + "\n")

    def send(self, message: dict[str, Any]) -> None:
        self.sent.append(message)
        if message.get("method") == "thread/resume":
            self.push(_ok(message, {}))
        elif message.get("method") == "turn/start":
            self.push(_ok(message, {"turn": {"id": "turn-1"}}))
        elif message.get("method") == "account/read":
            self.push(_ok(message, {"account": {"type": "chatgpt", "planType": "pro"}}))

    def readline(self) -> str:
        return self.inbox.get(timeout=5)

    def close(self) -> None:
        pass

    def sent_methods(self) -> list[str]:
        return [m["method"] for m in self.sent if "method" in m]


def test_a_status_check_during_a_turn_waits_instead_of_stealing_its_messages() -> None:
    # The workbench polls /codex/status while a fill request pumps a turn. Both
    # used to read the same stdout, so one swallowed the other's reply or the
    # turn's completion and both requests hung.
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport)
    outcome: dict[str, Any] = {}

    turn = threading.Thread(target=lambda: outcome.update(turn=client.run_turn("th-1", "go")))
    turn.start()
    deadline = time.monotonic() + 5
    while "turn/start" not in transport.sent_methods():
        assert time.monotonic() < deadline
        time.sleep(0.01)

    status = threading.Thread(target=lambda: outcome.update(account=client.account()))
    status.start()
    time.sleep(0.2)
    assert "account/read" not in transport.sent_methods()

    transport.push(
        {
            "jsonrpc": "2.0",
            "method": "item/completed",
            "params": {"item": {"type": "agentMessage", "text": '{"candidates": []}'}},
        }
    )
    transport.push(
        {"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"id": "turn-1"}}}
    )
    turn.join(timeout=5)
    status.join(timeout=5)

    assert outcome["turn"]["text"] == '{"candidates": []}'
    assert outcome["account"]["account"]["planType"] == "pro"


def test_an_interrupt_reaches_codex_while_another_thread_pumps_the_turn() -> None:
    # Stop used to queue behind the very turn it was meant to stop.
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport)
    outcome: dict[str, Any] = {}

    def turn() -> None:
        try:
            client.run_turn("th-1", "go")
        except GenerationError as error:
            outcome["error"] = str(error)

    worker = threading.Thread(target=turn)
    worker.start()
    deadline = time.monotonic() + 5
    while client.active_turn is None:
        assert time.monotonic() < deadline
        time.sleep(0.01)

    client.interrupt(*client.active_turn)

    interrupt = transport.sent[-1]
    assert interrupt["method"] == "turn/interrupt"
    assert interrupt["params"] == {"threadId": "th-1", "turnId": "turn-1"}
    transport.push(_ok(interrupt, {}))
    transport.push(
        {
            "jsonrpc": "2.0",
            "method": "turn/completed",
            "params": {"turn": {"id": "turn-1", "status": "interrupted"}},
        }
    )
    worker.join(timeout=5)

    assert outcome["error"] == "Stopped before Codex finished"
    assert client.active_turn is None


def test_a_turn_that_goes_silent_is_stopped_and_says_why() -> None:
    # A stalled model stream once held the client, and with it every Codex route,
    # for the best part of an hour.
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport, stall_timeout=0.2)
    outcome: dict[str, Any] = {}

    def turn() -> None:
        try:
            client.run_turn("th-1", "go")
        except GenerationError as error:
            outcome["error"] = str(error)

    worker = threading.Thread(target=turn)
    worker.start()
    deadline = time.monotonic() + 5
    while "turn/interrupt" not in transport.sent_methods():
        assert time.monotonic() < deadline, "the silent turn was never interrupted"
        time.sleep(0.01)

    interrupt = next(m for m in transport.sent if m.get("method") == "turn/interrupt")
    assert interrupt["params"] == {"threadId": "th-1", "turnId": "turn-1"}
    transport.push(_ok(interrupt, {}))
    transport.push(
        {
            "jsonrpc": "2.0",
            "method": "turn/completed",
            "params": {"turn": {"id": "turn-1", "status": "interrupted"}},
        }
    )
    worker.join(timeout=5)

    assert "stopped responding" in outcome["error"]
    assert client.active_turn is None


def _run_until_interrupted(
    client: codex.CodexAppServerClient, transport: BlockingTransport, event: Callable[[], dict]
) -> str:
    """Run a turn that keeps streaming ``event()`` until the watchdog interrupts it."""
    outcome: dict[str, Any] = {}

    def turn() -> None:
        try:
            client.run_turn("th-1", "go")
        except GenerationError as error:
            outcome["error"] = str(error)

    worker = threading.Thread(target=turn)
    worker.start()
    deadline = time.monotonic() + 10
    while "turn/interrupt" not in transport.sent_methods():
        assert time.monotonic() < deadline, "the runaway turn was never interrupted"
        transport.push(event())
        time.sleep(0.02)
    interrupt = next(m for m in transport.sent if m.get("method") == "turn/interrupt")
    transport.push(_ok(interrupt, {}))
    transport.push(
        {
            "jsonrpc": "2.0",
            "method": "turn/completed",
            "params": {"turn": {"id": "turn-1", "status": "interrupted"}},
        }
    )
    worker.join(timeout=5)
    return outcome["error"]


def _delta(text: str) -> dict:
    return {"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": text}}


def test_an_answer_that_turns_into_blank_space_is_stopped() -> None:
    # A stuck translation streamed for twenty minutes without ever going quiet, so the
    # silence check never fired.
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport, stall_timeout=1, blank_run_chars=200)
    first = [True]

    def event() -> dict:
        if first[0]:
            first[0] = False
            return _delta('{"units": [')
        return _delta("\n    " * 10)

    assert "endless blank space" in _run_until_interrupted(client, transport, event)


def test_an_answer_that_runs_past_the_size_limit_is_stopped() -> None:
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport, stall_timeout=1, max_answer_chars=500)

    error = _run_until_interrupted(client, transport, lambda: _delta("the teaching, the teaching "))

    assert "passed 500 characters" in error


def test_a_turn_that_keeps_busy_past_the_time_limit_is_stopped() -> None:
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport, stall_timeout=1, turn_timeout=0.4)

    error = _run_until_interrupted(
        client, transport, lambda: {"jsonrpc": "2.0", "method": "item/started", "params": {}}
    )

    assert "still working after" in error


def test_a_turn_that_keeps_talking_is_not_stopped() -> None:
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport, stall_timeout=0.3)
    outcome: dict[str, Any] = {}

    worker = threading.Thread(target=lambda: outcome.update(turn=client.run_turn("th-1", "go")))
    worker.start()
    # Events arrive more often than the stall timeout, for longer than it in total.
    for _ in range(6):
        time.sleep(0.1)
        transport.push({"jsonrpc": "2.0", "method": "item/started", "params": {}})
    transport.push(
        {"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"id": "turn-1"}}}
    )
    worker.join(timeout=5)

    assert "turn/interrupt" not in transport.sent_methods()
    assert "turn" in outcome


def test_status_during_a_turn_reports_busy_without_waiting(monkeypatch) -> None:
    monkeypatch.setattr(codex, "codex_executable", lambda: "/usr/bin/codex")
    transport = BlockingTransport()
    client = codex.CodexAppServerClient(transport=transport)
    client.initialized = True
    client.active_turn = ("th-1", "turn-1")

    started = time.monotonic()
    status = codex.describe_status(client)

    assert status["status"] == codex.STATUS_BUSY
    assert time.monotonic() - started < 1
    assert "account/read" not in transport.sent_methods()


def test_status_reports_not_installed_when_codex_is_missing(monkeypatch) -> None:
    monkeypatch.setattr(codex, "codex_executable", lambda: None)
    status = codex.describe_status(None)

    assert status["status"] == codex.STATUS_NOT_INSTALLED
    assert status["local_only"] is True


def test_status_reports_not_signed_in_without_asking_for_an_api_key(monkeypatch) -> None:
    monkeypatch.setattr(codex, "codex_executable", lambda: "/usr/bin/codex")

    def handler(message, _transport):
        return [_ok(message, {"authenticated": False})]

    client = _client(handler)
    client.initialized = True
    status = codex.describe_status(client)

    assert status["status"] == codex.STATUS_NOT_SIGNED_IN
    assert "api key" not in status["detail"].lower()


def test_ready_status_exposes_plan_but_never_credentials(monkeypatch) -> None:
    monkeypatch.setattr(codex, "codex_executable", lambda: "/usr/bin/codex")

    def handler(message, _transport):
        # The shape the live app server actually returns: mode and plan are
        # nested under "account", alongside the signed-in email.
        return [
            _ok(
                message,
                {
                    "account": {
                        "type": "chatgpt",
                        "email": "someone@example.com",
                        "planType": "pro",
                    },
                    "requiresOpenaiAuth": True,
                    "accessToken": "secret-token-value",
                    "refreshToken": "secret-refresh-value",
                },
            )
        ]

    client = _client(handler)
    client.initialized = True
    status = codex.describe_status(client)

    assert status["status"] == codex.STATUS_READY
    assert status["auth_mode"] == "chatgpt"
    assert status["plan_type"] == "pro"
    serialised = json.dumps(status)
    assert "secret-token-value" not in serialised
    assert "secret-refresh-value" not in serialised
    assert "accessToken" not in serialised
    # The email is in the account record but has no business in the panel.
    assert "someone@example.com" not in serialised


def test_signed_out_account_is_not_reported_as_ready(monkeypatch) -> None:
    monkeypatch.setattr(codex, "codex_executable", lambda: "/usr/bin/codex")

    def handler(message, _transport):
        return [_ok(message, {"account": None, "requiresOpenaiAuth": True})]

    client = _client(handler)
    client.initialized = True

    assert codex.describe_status(client)["status"] == codex.STATUS_NOT_SIGNED_IN


def test_transport_resolves_the_executable_through_path(monkeypatch) -> None:
    """Regression: Popen("codex") raises WinError 2 on Windows, where the real
    entry point is codex.CMD. The spawn must use the resolved path."""
    spawned: dict[str, object] = {}

    class FakePopen:
        def __init__(self, argv, **kwargs):
            spawned["argv"] = argv
            self.stdin = None
            self.stdout = None

        def poll(self):
            return 0

    monkeypatch.setattr(codex.shutil, "which", lambda name: r"C:\npm\codex.CMD")
    monkeypatch.setattr(codex.subprocess, "Popen", FakePopen)

    codex.StdioTransport("codex").close()

    assert spawned["argv"][0] == r"C:\npm\codex.CMD"
    assert spawned["argv"][1:] == ["app-server", "--listen", "stdio://"]


def test_transport_runs_codex_in_an_empty_directory_outside_the_repository(monkeypatch) -> None:
    # From the repository Codex read AGENTS.md and explored the codebase before every
    # answer, adding tool calls and commentary to each translation turn.
    spawned: dict[str, Any] = {}

    class FakePopen:
        def __init__(self, argv, **kwargs):
            spawned.update(kwargs)
            self.stdin = None
            self.stdout = None

        def poll(self):
            return 0

    monkeypatch.setattr(codex.subprocess, "Popen", FakePopen)

    transport = codex.StdioTransport("codex")
    workdir = Path(spawned["cwd"])

    assert workdir.is_dir() and not any(workdir.iterdir())
    assert workdir.resolve() != Path.cwd().resolve()
    transport.close()
    assert not workdir.exists()


def test_client_reports_a_clear_error_when_codex_is_not_found(monkeypatch) -> None:
    monkeypatch.setattr(codex, "codex_executable", lambda: None)
    client = codex.CodexAppServerClient()

    with pytest.raises(GenerationError, match="could not be found"):
        client.connect()


@pytest.fixture
def no_codex_anywhere(monkeypatch, tmp_path):
    """No codex on this server's PATH, the system PATH or an install folder; no saved path."""
    monkeypatch.setattr(codex, "_settings_file", lambda: tmp_path / "local" / "codex.json")
    monkeypatch.setattr(codex.shutil, "which", lambda name, path=None: None)
    monkeypatch.setattr(codex, "_system_path", lambda: "")
    monkeypatch.setattr(codex, "_known_locations", lambda: [tmp_path / "npm" / "codex.cmd"])
    return tmp_path


def test_codex_is_found_on_the_current_system_path_when_this_servers_path_is_stale(
    monkeypatch, no_codex_anywhere
) -> None:
    """Regression: a server started from an old terminal kept a PATH without codex on it,
    so every Codex button said codex was not installed."""
    npm = r"C:\Users\me\AppData\Roaming\npm"
    monkeypatch.setattr(codex, "_system_path", lambda: npm)
    monkeypatch.setattr(
        codex.shutil, "which", lambda name, path=None: npm + r"\codex.CMD" if path else None
    )

    found = codex.locate_codex()

    assert found["path"] == npm + r"\codex.CMD"
    assert found["source"] == "system_path"


def test_codex_is_found_in_its_install_folder_when_no_path_has_it(no_codex_anywhere) -> None:
    installed = no_codex_anywhere / "npm" / "codex.cmd"
    installed.parent.mkdir()
    installed.write_text("@echo off\n")

    found = codex.locate_codex()

    assert found["path"] == str(installed)
    assert found["source"] == "known_location"


def test_status_lists_every_place_looked_when_codex_is_missing(no_codex_anywhere) -> None:
    status = codex.describe_status(None)

    assert status["status"] == codex.STATUS_NOT_INSTALLED
    assert status["executable"] is None
    assert status["searched"] == [
        "This server's PATH",
        str(no_codex_anywhere / "npm" / "codex.cmd"),
    ]


def test_a_path_set_in_the_workbench_is_checked_saved_and_used_first(
    monkeypatch, no_codex_anywhere
) -> None:
    chosen = no_codex_anywhere / "bin" / "codex.exe"
    chosen.parent.mkdir()
    chosen.write_text("")
    monkeypatch.setattr(codex, "_codex_version", lambda path: "codex-cli 9.9.9")

    result = codex.set_configured_executable(f'"{chosen}"')

    assert result == {"configured": str(chosen), "version": "codex-cli 9.9.9"}
    status = codex.describe_status(None)
    assert status["status"] == codex.STATUS_AVAILABLE
    assert status["executable"] == str(chosen)
    assert status["executable_source"] == "configured"

    assert codex.set_configured_executable("") == {"configured": None}
    assert codex.describe_status(None)["status"] == codex.STATUS_NOT_INSTALLED


def test_a_path_to_a_missing_file_is_refused(no_codex_anywhere) -> None:
    with pytest.raises(ValidationError, match="No file at"):
        codex.set_configured_executable(str(no_codex_anywhere / "nope.exe"))
    assert codex.configured_executable() is None


def test_a_path_to_something_other_than_codex_is_refused(monkeypatch, no_codex_anywhere) -> None:
    other = no_codex_anywhere / "python.exe"
    other.write_text("")

    class Completed:
        returncode = 0
        stdout = "Python 3.11.9"
        stderr = ""

    monkeypatch.setattr(codex.subprocess, "run", lambda *args, **kwargs: Completed())

    with pytest.raises(ValidationError, match="does not look like Codex"):
        codex.set_configured_executable(str(other))
    assert codex.configured_executable() is None


def test_a_saved_path_that_has_gone_missing_is_reported(no_codex_anywhere) -> None:
    settings = no_codex_anywhere / "local" / "codex.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"executable": str(no_codex_anywhere / "gone.exe")}))

    status = codex.describe_status(None)

    assert status["status"] == codex.STATUS_NOT_INSTALLED
    assert "does not exist" in status["detail"]
    assert status["configured_executable"] == str(no_codex_anywhere / "gone.exe")


def test_the_child_path_adds_only_missing_system_entries(monkeypatch) -> None:
    """Regression: appending the whole system PATH to a fresh one doubled it past the
    8191 characters cmd.exe can search, so codex.cmd could not find node."""
    sep = codex.os.pathsep
    # No drive letters: os.pathsep is ":" off Windows, which would split "C:\...".
    monkeypatch.setenv("PATH", sep.join([r"\Windows\System32", r"\Program Files\nodejs"]))
    monkeypatch.setattr(
        codex,
        "_system_path",
        lambda: sep.join([r"\Windows\System32", r"\Users\me\AppData\Roaming\npm\\", ""]),
    )

    path = codex._child_env()["PATH"].split(sep)

    assert path == [
        r"\Windows\System32",
        r"\Program Files\nodejs",
        r"\Users\me\AppData\Roaming\npm\\",
    ]


def test_a_codex_that_exits_at_start_reports_what_it_printed() -> None:
    class DeadTransport(FakeTransport):
        def readline(self) -> str:
            return ""

        def stderr_tail(self) -> str:
            return "'\"node\"' is not recognized as an internal or external command"

    client = codex.CodexAppServerClient(transport=DeadTransport(lambda message, t: []))

    with pytest.raises(GenerationError, match="node.*is not recognized"):
        client.connect()


def test_connect_with_restart_replaces_a_dead_app_server(monkeypatch) -> None:
    dead = codex.CodexAppServerClient(transport=FakeTransport(lambda message, t: []))
    dead.initialized = True
    codex.set_active_client(dead)
    started: list[str] = []

    def fake_connect(self) -> dict[str, Any]:
        started.append(str(self.executable))
        self.initialized = True
        return {}

    monkeypatch.setattr(codex, "codex_executable", lambda: "/usr/bin/codex")
    monkeypatch.setattr(codex.CodexAppServerClient, "connect", fake_connect)
    try:
        assert codex.connect() is dead
        fresh = codex.connect(restart=True)
        assert fresh is not dead and dead.transport is None
        assert started == ["/usr/bin/codex"]
    finally:
        codex.set_active_client(None)


def test_adapter_is_registered_and_normalises_a_turn_into_a_generation_response() -> None:
    assert ADAPTERS["codex-app-server"] is CodexAppServerAdapter

    def handler(message, _transport):
        if message.get("method") == "thread/start":
            return [_ok(message, {"thread": {"id": "th-9"}})]
        if message.get("method") == "turn/start":
            return [
                _ok(message, {"turn": {"id": "turn-9"}}),
                {
                    "jsonrpc": "2.0",
                    "method": "item/completed",
                    "params": {
                        "item": {"type": "agentMessage", "text": '{"candidates": [{"text": "x"}]}'}
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "method": "turn/completed",
                    "params": {"threadId": "th-9", "turn": {"id": "turn-9", "status": "completed"}},
                },
            ]
        return [_ok(message, {})]

    adapter = CodexAppServerAdapter(
        {"adapter": "codex-app-server", "model": "gpt-5-codex"}, client=_client(handler)
    )
    response = adapter.generate_json(
        GenerationRequest(
            prompt="translate ps001.v001.a",
            contract={"type": "object"},
            model="gpt-5-codex",
            seed=7,
        )
    )

    assert response.payload == {"candidates": [{"text": "x"}]}
    assert response.runtime_metadata["provider"] == codex.PROVIDER_NAME
    assert response.runtime_metadata["thread_id"] == "th-9"
    assert response.runtime_metadata["turn_id"] == "turn-9"


def test_build_adapter_rejects_an_unknown_adapter_but_accepts_codex() -> None:
    assert isinstance(
        build_adapter({"adapter": "codex-app-server"}),
        CodexAppServerAdapter,
    )
    with pytest.raises(GenerationError):
        build_adapter({"adapter": "not-a-real-adapter"})
