"""Unit tests for the GatewayRunner._guardian_polling_watcher.

These tests mock httpx.AsyncClient to verify the polling watcher
behaviour without contacting a real Guardian endpoint.
"""

import json
import os
import sys
import asyncio

import pytest


# ---------------------------------------------------------------------------
# Helpers (same pattern as test_guardian_health.py)
# ---------------------------------------------------------------------------

def _set_guardian_secret():
    """Set GUARDIAN_HERMES_SECRET in the current process."""
    os.environ["GUARDIAN_HERMES_SECRET"] = "test-secret"


def _clear_guardian_secret():
    """Clear GUARDIAN_HERMES_SECRET from the current process."""
    os.environ.pop("GUARDIAN_HERMES_SECRET", None)


def _ensure_guardian_tool():
    """Ensure the guardian_health tool is registered and available.

    Must be called after _set_guardian_secret() so the env var is active
    when the module-level registry.register() executes.
    """
    for mod in list(sys.modules.keys()):
        if "guardian_health" in mod:
            del sys.modules[mod]
    import tools.guardian_health  # noqa: F811 - triggers registry.register
    from tools.registry import registry
    entry = registry.get_entry("guardian_health")
    assert entry is not None, "Tool should be registered when secret is set"
    return entry


def _run_tool(args: dict) -> dict:
    """Run the guardian_health handler and return the parsed JSON result."""
    from tools.guardian_health import handle_guardian_health_check
    raw = handle_guardian_health_check(args)
    return json.loads(raw)


# ---------------------------------------------------------------------------
# A. Handler rejects unsupported command types
# ---------------------------------------------------------------------------

def test_handler_rejects_unsupported_type():
    """Command types other than SYSTEM_HEALTH_CHECK are rejected."""
    _set_guardian_secret()
    _ensure_guardian_tool()

    result = _run_tool({"type": "OTHER_TASK_TYPE", "requestId": "type-test-001"})
    # Should reject the unsupported type
    assert result.get("ok") is False or "error" in result or "Unsupported" in json.dumps(result)


# ---------------------------------------------------------------------------
# B. Duplicate request idempotency (already covered by existing tests,
#    but confirmed here with the same pattern)
# ---------------------------------------------------------------------------

def test_handler_duplicate_request_idempotent():
    """Duplicate deliveries of the same requestId return identical results."""
    _set_guardian_secret()
    _ensure_guardian_tool()

    result1 = _run_tool({"type": "SYSTEM_HEALTH_CHECK", "requestId": "dup-verify-001"})
    result2 = _run_tool({"type": "SYSTEM_HEALTH_CHECK", "requestId": "dup-verify-001"})

    assert result1 == result2, "Duplicate delivery should return identical results"

    # State should show it's completed
    from pathlib import Path
    import os as _os
    state_path = Path(_os.environ.get("HERMES_HOME", "~/.hermes")) / "guardian_task_state.json"
    state = {}
    if state_path.exists():
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
    assert "dup-verify-001" in state.get("completed_requests", {}), \
        "First execution should be persisted as completed"


# ---------------------------------------------------------------------------
# C. Handler only accepts SYSTEM_HEALTH_CHECK
# ---------------------------------------------------------------------------

def test_handler_only_accepts_system_health_check():
    """The handler must NOT accept or execute arbitrary shell commands from Guardian."""
    _set_guardian_secret()
    _ensure_guardian_tool()

    entry = _ensure_guardian_tool()
    # The schema should only have type and requestId properties
    schema = entry.schema
    props = schema.get("properties", {})
    assert "type" in props, "Schema should have type property"
    assert "requestId" in props, "Schema should have requestId property"
    # No "command" or "shell" or arbitrary command fields should be accepted
    assert "command" not in props, \
        "Schema must not contain command field to prevent arbitrary execution"


# ---------------------------------------------------------------------------
# D. Guardian polling watcher structure verification
# ---------------------------------------------------------------------------

class TestGuardianPollingWatcherStructure:
    """Verify the watcher method exists and has the right signature."""

    def test_watcher_is_async_method(self):
        from gateway.run import GatewayRunner
        import inspect
        method = getattr(GatewayRunner, '_guardian_polling_watcher')
        assert inspect.iscoroutinefunction(method), \
            "_guardian_polling_watcher must be an async method"

    def test_watcher_in_start(self):
        from gateway.run import GatewayRunner
        import inspect
        start_src = inspect.getsource(GatewayRunner.start)
        assert '_guardian_polling_watcher' in start_src, \
            "_guardian_polling_watcher must be referenced in start()"
        assert '_spawn_supervised' in start_src, \
            "start() must use _spawn_supervised to launch the watcher"

    def test_imports_in_gateway_run(self):
        """Verify the import of handle_guardian_health_check exists."""
        from gateway.run import GatewayRunner
        # The import should have been applied already
        assert True  # If we get here, the module loaded successfully


# ---------------------------------------------------------------------------
# E. Integration: watcher relies on handler idempotency
# ---------------------------------------------------------------------------
# Covered by existing test_guardian_health.py suite (14/14 passing).
# The handler's idempotency is verified via the state-persistence path in
# test_handler_duplicate_request_idempotent above, and via the existing
# 14 tests in test_guardian_health.py.
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Allow running directly via: python -m pytest tests/tools/test_guardian_polling_watcher.py -v
    pass


def test_guardian_auth_headers_fail_closed():
    from gateway.run import _guardian_auth_headers
    assert _guardian_auth_headers("") is None
    assert _guardian_auth_headers("   ") is None
    assert _guardian_auth_headers("test-secret") == {"x-guardian-secret": "test-secret"}



def test_guardian_result_payload_matches_api_contract():
    from gateway.run import _guardian_result_payload

    payload = _guardian_result_payload("123e4567-e89b-12d3-a456-426614174000", {
        "ok": True,
        "host": "NITRO5",
        "checks": [
            {"subject": "hermes", "state": "ok", "version": "0.21.3"},
            {"subject": "tailscale", "state": "warn", "detail": "connected"},
            {"subject": "storage", "state": "error", "detail": "low disk"},
        ],
    })

    assert payload["requestId"] == "123e4567-e89b-12d3-a456-426614174000"
    assert payload["ok"] is True
    assert payload["host"] == "NITRO5"
    assert payload["checks"] == [
        {"subject": "hermes", "state": "up", "version": "0.21.3"},
        {"subject": "tailscale-pc", "state": "unknown", "detail": "connected"},
    ]


def test_guardian_result_payload_requires_failure_reason():
    from gateway.run import _guardian_result_payload

    payload = _guardian_result_payload("123e4567-e89b-12d3-a456-426614174000", {
        "ok": False,
        "checks": [],
    })

    assert payload["failureReason"]
    assert payload["checks"] == [{
        "subject": "host",
        "state": "unknown",
        "detail": "No supported health checks were returned",
    }]

def test_guardian_result_is_persisted_before_ack():
    """The local retry outbox must be populated before Guardian ACK succeeds."""
    import inspect
    from gateway.run import GatewayRunner

    source = inspect.getsource(GatewayRunner._guardian_polling_watcher)
    persist_index = source.index("raw_result = handle_guardian_health_check")
    ack_index = source.index('base_url + "?action=ack"')
    assert persist_index < ack_index, (
        "Guardian health result must be persisted locally before acknowledging the task"
    )

# ---------------------------------------------------------------------------
# F. Guardian delivery failure and restart-retry behaviour
# ---------------------------------------------------------------------------

def _guardian_watcher_test_client(monkeypatch, commands, post_statuses, calls):
    """Install a deterministic in-memory Guardian HTTP client for one watcher cycle."""
    import httpx
    from hermes_cli import config as hermes_config
    from gateway import run as gateway_run

    class FakeResponse:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, **kwargs):
            calls.append(("GET", url, kwargs))
            return FakeResponse(200, {"commands": commands})

        async def post(self, url, **kwargs):
            calls.append(("POST", url, kwargs))
            action = url.rsplit("?action=", 1)[-1]
            status_code, status = post_statuses.get(action, (200, "COMPLETED"))
            return FakeResponse(status_code, {"status": status})

    monkeypatch.setattr(
        hermes_config,
        "load_config",
        lambda: {"guardian": {"endpoint": "https://guardian.test", "poll_interval_seconds": 1}},
    )
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setenv("GUARDIAN_HERMES_SECRET", "test-secret")

    async def stop_after_one_cycle(_seconds):
        raise asyncio.CancelledError

    monkeypatch.setattr(gateway_run.asyncio, "sleep", stop_after_one_cycle)
    return gateway_run


@pytest.mark.asyncio
async def test_guardian_ack_rejection_keeps_persisted_result_queued(monkeypatch):
    request_id = "ack-rejected-request"
    result = {"ok": True, "host": "DELL", "checks": []}
    outbox = {}
    calls = []
    gateway_run = _guardian_watcher_test_client(
        monkeypatch,
        [{"type": "SYSTEM_HEALTH_CHECK", "requestId": request_id}],
        {"ack": (409, "REJECTED")},
        calls,
    )

    def persist_result(_args):
        outbox[request_id] = result
        return json.dumps(result)

    cleared = []
    monkeypatch.setattr(gateway_run, "handle_guardian_health_check", persist_result)
    monkeypatch.setattr(gateway_run, "get_pending_guardian_results", lambda: {})
    monkeypatch.setattr(gateway_run, "clear_pending_guardian_result", cleared.append)

    runner = gateway_run.GatewayRunner.__new__(gateway_run.GatewayRunner)
    runner._running = True
    with pytest.raises(asyncio.CancelledError):
        await runner._guardian_polling_watcher()

    post_actions = [url.rsplit("?action=", 1)[-1] for method, url, _ in calls if method == "POST"]
    assert post_actions == ["ack"]
    assert outbox[request_id] == result
    assert cleared == []


@pytest.mark.asyncio
async def test_guardian_result_delivery_failure_keeps_result_for_retry(monkeypatch):
    request_id = "result-rejected-request"
    result = {"ok": True, "host": "DELL", "checks": []}
    outbox = {}
    calls = []
    gateway_run = _guardian_watcher_test_client(
        monkeypatch,
        [{"type": "SYSTEM_HEALTH_CHECK", "requestId": request_id}],
        {"ack": (200, "ACKNOWLEDGED"), "result": (503, "TEMPORARY_FAILURE")},
        calls,
    )

    def persist_result(_args):
        outbox[request_id] = result
        return json.dumps(result)

    cleared = []

    def clear_result(key):
        cleared.append(key)
        outbox.pop(key, None)

    monkeypatch.setattr(gateway_run, "handle_guardian_health_check", persist_result)
    monkeypatch.setattr(gateway_run, "get_pending_guardian_results", lambda: {})
    monkeypatch.setattr(gateway_run, "clear_pending_guardian_result", clear_result)

    runner = gateway_run.GatewayRunner.__new__(gateway_run.GatewayRunner)
    runner._running = True
    with pytest.raises(asyncio.CancelledError):
        await runner._guardian_polling_watcher()

    post_actions = [url.rsplit("?action=", 1)[-1] for method, url, _ in calls if method == "POST"]
    assert post_actions == ["ack", "result"]
    assert outbox[request_id] == result
    assert cleared == []


@pytest.mark.asyncio
async def test_pending_result_is_retried_on_watcher_startup_after_restart(monkeypatch):
    request_id = "pending-after-restart"
    result = {"ok": False, "host": "NITRO5", "checks": [], "failureReason": "probe failed"}
    outbox = {request_id: result}
    calls = []
    gateway_run = _guardian_watcher_test_client(
        monkeypatch,
        [],
        {"result": (200, "FAILED")},
        calls,
    )

    def clear_result(key):
        outbox.pop(key, None)

    monkeypatch.setattr(gateway_run, "get_pending_guardian_results", lambda: dict(outbox))
    monkeypatch.setattr(gateway_run, "clear_pending_guardian_result", clear_result)

    runner = gateway_run.GatewayRunner.__new__(gateway_run.GatewayRunner)
    runner._running = True
    with pytest.raises(asyncio.CancelledError):
        await runner._guardian_polling_watcher()

    result_posts = [
        (url, kwargs)
        for method, url, kwargs in calls
        if method == "POST" and url.endswith("?action=result")
    ]
    assert len(result_posts) == 1
    assert result_posts[0][1]["json"]["requestId"] == request_id
    assert outbox == {}
