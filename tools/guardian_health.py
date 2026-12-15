"""Guardian ↔ Hermes task execution.

Polls the existing Guardian command endpoint (/api/public/hermes-commands),
claims SYSTEM_HEALTH_CHECK tasks, executes a fixed read-only health check,
and submits results through the existing Guardian ACK/result mechanisms.

Do NOT create a new queue, new Guardian endpoints, or rebuild telemetry.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from hermes_constants import get_hermes_home
from tools.registry import registry
from utils import env_var_enabled

logger = logging.getLogger(__name__)
_task_state_lock = threading.RLock()

# ---------------------------------------------------------------------------
# Idempotency state (persisted to HERMES_HOME)
# ---------------------------------------------------------------------------

_guardian_task_state_path = Path(get_hermes_home()) / "guardian_task_state.json"


def _load_task_state() -> Dict[str, Any]:
    """Load persisted task state, including results awaiting Guardian delivery."""
    with _task_state_lock:
        if _guardian_task_state_path.exists():
            try:
                with open(_guardian_task_state_path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                if not isinstance(state, dict):
                    raise ValueError("Guardian task state must be a JSON object")
            except Exception as exc:
                logger.exception("Guardian task state is unreadable; refusing to discard it")
                raise RuntimeError("Guardian task state cannot be read safely") from exc
        else:
            state = {}
        state.setdefault("completed_requests", {})
        state.setdefault("acked_requests", {})
        state.setdefault("pending_results", {})
        return state


def _save_task_state(state: Dict[str, Any]) -> None:
    """Atomically persist task state; raise if durability cannot be guaranteed."""
    with _task_state_lock:
        _guardian_task_state_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                dir=str(_guardian_task_state_path.parent),
                prefix=f".{_guardian_task_state_path.name}.", suffix=".tmp",
                delete=False) as temp_file:
                temp_path = Path(temp_file.name)
                json.dump(state, temp_file, ensure_ascii=False)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_path, _guardian_task_state_path)
        except Exception:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove temporary Guardian state file %s", temp_path)
            logger.exception("Failed to atomically save Guardian task state")
            raise


def get_pending_guardian_results() -> Dict[str, Dict[str, Any]]:
    """Return a snapshot of results that still need Guardian delivery."""
    with _task_state_lock:
        return dict(_load_task_state().get("pending_results", {}))


def clear_pending_guardian_result(request_id: str) -> None:
    """Remove a result from the retry outbox after Guardian confirms it."""
    with _task_state_lock:
        state = _load_task_state()
        if request_id in state.get("pending_results", {}):
            state["pending_results"].pop(request_id, None)
            _save_task_state(state)


# ---------------------------------------------------------------------------
# Health check implementation
# ---------------------------------------------------------------------------


def _parse_tailscale_status(payload: Dict[str, Any]) -> Dict[str, str]:
    """Extract the local Tailscale identity from the CLI JSON payload."""
    if not isinstance(payload, dict):
        raise ValueError("Tailscale status must be a JSON object")
    self_status = payload.get("Self")
    if not isinstance(self_status, dict):
        raise ValueError("Tailscale status is missing Self")
    ips = self_status.get("TailscaleIPs")
    if not isinstance(ips, list):
        ips = []
    ip_address = next((ip for ip in ips if isinstance(ip, str) and ip), "")
    dns_name = self_status.get("DNSName")
    return {"ip": ip_address, "dns_name": dns_name if isinstance(dns_name, str) else ""}


def _run_health_check() -> Dict[str, Any]:
    """Execute the fixed read-only SYSTEM_HEALTH_CHECK.

    Reports on existing local components where safely available:
    - Hermes (version from package)
    - Platform hostname
    - Ollama (if reachable)
    - CUA (Computer Use Agent status)
    - Tailscale (if configured)

    Returns structured data equivalent to:
    {
      "ok": true/false,
      "host": "<hostname>",
      "checks": [
        {
          "subject": "<component>",
          "state": "<state>",
          "version": "<version if known>",
          "detail": "<optional>"
        }
      ],
      "failureReason": "<only on failure>"
    }
    """
    import platform as _platform_module

    hostname = _platform_module.node()
    checks: list[Dict[str, Any]] = []
    ok = True
    failure_reason: Optional[str] = None

    # Hermes version
    try:
        import hermes_agent
        version = getattr(hermes_agent, "__version__", "unknown")
        checks.append(
            {
                "subject": "hermes",
                "state": "ok",
                "version": str(version),
                "detail": "Hermes agent running",
            }
        )
    except Exception as e:
        ok = False
        failure_reason = f"Failed to determine Hermes version: {e}"
        checks.append(
            {
                "subject": "hermes",
                "state": "error",
                "detail": failure_reason,
            }
        )

    # Platform hostname
    checks.append(
        {
            "subject": "host",
            "state": "ok",
            "version": hostname,
            "detail": f"Hostname: {hostname}",
        }
    )

    # Ollama check (simple subprocess probe)
    try:
        result = subprocess.run(
            ["ollama", "ps"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            checks.append(
                {
                    "subject": "ollama",
                    "state": "ok",
                    "version": "running",
                    "detail": result.stdout.strip() or "Ollama running",
                }
            )
        else:
            checks.append(
                {
                    "subject": "ollama",
                    "state": "warn",
                    "detail": "Ollama not responding",
                }
            )
    except Exception:
        checks.append(
            {
                "subject": "ollama",
                "state": "unavailable",
                "detail": "Ollama not installed or not reachable",
            }
        )

    # Tailscale check
    try:
        result = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            ts = _parse_tailscale_status(json.loads(result.stdout))
            if ts["ip"]:
                checks.append(
                    {
                        "subject": "tailscale",
                        "state": "ok",
                        "version": ts["dns_name"] or "connected",
                        "detail": f"Tailscale IP: {ts['ip']}",
                    }
                )
            else:
                checks.append(
                    {
                        "subject": "tailscale",
                        "state": "warn",
                        "detail": "Tailscale connected but no DNS address",
                    }
                )
        else:
            checks.append(
                {
                    "subject": "tailscale",
                    "state": "warn",
                    "detail": "Tailscale not configured",
                }
            )
    except Exception:
        checks.append(
            {
                "subject": "tailscale",
                "state": "unavailable",
                "detail": "Tailscale not installed",
            }
        )

    # CUA (Computer Use Agent) check
    try:
        # Check if CUA-related files or state exists
        cua_path = Path(get_hermes_home()) / "cua_state.json"
        if cua_path.exists():
            with open(cua_path, "r", encoding="utf-8") as f:
                cua_data = json.load(f)
            checks.append(
                {
                    "subject": "cua",
                    "state": "ok",
                    "version": cua_data.get("version", "unknown"),
                    "detail": f"CUA state present (sessions: {cua_data.get('session_count', 0)})",
                }
            )
        else:
            checks.append(
                {
                    "subject": "cua",
                    "state": "unavailable",
                    "detail": "CUA state not found",
                }
            )
    except Exception:
        checks.append(
            {
                "subject": "cua",
                "state": "unavailable",
                "detail": "CUA check failed",
            }
        )

    # Storage check (disk usage)
    try:
        import shutil
        total, used, free = shutil.disk_usage(".")
        free_pct = (free / total) * 100 if total > 0 else 0
        if free_pct >= 20:
            storage_state = "ok"
        elif free_pct >= 10:
            storage_state = "warn"
        else:
            storage_state = "error"
            ok = False
        storage_detail = f"Disk: {free / (1024**3):.1f} GB free of {total / (1024**3):.1f} GB total ({free_pct:.1f}% free)"
        checks.append(
            {
                "subject": "storage",
                "state": storage_state,
                "detail": storage_detail,
            }
        )
    except Exception as e:
        checks.append(
            {
                "subject": "storage",
                "state": "unavailable",
                "detail": f"Storage check failed: {e}",
            }
        )

    # Memory check
    try:
        memory_detail = ""
        import os as _os
        try:
            # Try reading /proc/meminfo (Linux)
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                meminfo = f.read()
            total_kb = None
            free_kb = None
            for line in meminfo.splitlines():
                if line.startswith("MemTotal:"):
                    total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    free_kb = int(line.split()[1])
            if total_kb and free_kb:
                total_mb = total_kb / 1024
                free_mb = free_kb / 1024
                free_pct = (free_kb / total_kb) * 100
                memory_detail = f"Memory: {free_mb:.1f} MB free of {total_mb:.1f} MB total ({free_pct:.1f}% free)"
                if free_pct >= 20:
                    memory_state = "ok"
                elif free_pct >= 10:
                    memory_state = "warn"
                else:
                    memory_state = "error"
                    ok = False
            else:
                raise ValueError("Could not parse meminfo")
        except Exception:
            # Fallback: use python internal stats
            try:
                import subprocess
                result = subprocess.run(
                    ["free", "-b"], capture_output=True, text=True, timeout=5
                )
                lines = result.stdout.strip().splitlines()
                # Find the "Mem:" line
                for line in lines:
                    if line.startswith("Mem:"):
                        parts = line.split()
                        total = int(parts[1])
                        free = int(parts[3])
                        free_pct = (free / total) * 100 if total > 0 else 0
                        memory_detail = f"Memory: {free / (1024**3):.2f} GB free of {total / (1024**3):.2f} GB total ({free_pct:.1f}% free)"
                        if free_pct >= 20:
                            memory_state = "ok"
                        elif free_pct >= 10:
                            memory_state = "warn"
                        else:
                            memory_state = "error"
                            ok = False
                        break
                else:
                    raise ValueError("Could not find Mem: line in free output")
            except Exception:
                checks.append(
                    {
                        "subject": "memory",
                        "state": "unavailable",
                        "detail": "Memory check unavailable",
                    }
                )
                memory_state = "unavailable"
                memory_detail = "Memory check unavailable"
        if "memory_state" in dir():
            checks.append(
                {
                    "subject": "memory",
                    "state": memory_state,
                    "detail": memory_detail,
                }
            )
    except Exception:
        checks.append(
            {
                "subject": "memory",
                "state": "unavailable",
                "detail": "Memory check failed",
            }
        )

    # Process check
    try:
        process_detail = ""
        try:
            # Try /proc/entry count (Linux)
            import os
            proc_entries = os.listdir("/proc")
            # Filter to numeric PIDs
            pids = [entry for entry in proc_entries if entry.isdigit()]
            process_count = len(pids)
            process_detail = f"Processes: {process_count} running"
            # State based on process count
            if process_count >= 100:
                process_state = "ok"
            elif process_count >= 10:
                process_state = "warn"
            else:
                process_state = "info"
            checks.append(
                {
                    "subject": "process",
                    "state": process_state,
                    "detail": process_detail,
                }
            )
        except Exception:
            # Fallback: count current process via ps
            try:
                import subprocess
                result = subprocess.run(
                    ["ps", "-eo", "pid", "--no-headers"], capture_output=True, text=True, timeout=5
                )
                pids = [line.strip() for line in result.stdout.splitlines() if line.strip()]
                process_count = len(pids)
                process_detail = f"Processes: {process_count} running"
                if process_count >= 100:
                    process_state = "ok"
                elif process_count >= 10:
                    process_state = "warn"
                else:
                    process_state = "info"
                checks.append(
                    {
                        "subject": "process",
                        "state": process_state,
                        "detail": process_detail,
                    }
                )
            except Exception:
                checks.append(
                    {
                        "subject": "process",
                        "state": "unavailable",
                        "detail": "Process check unavailable",
                    }
                )
    except Exception:
        checks.append(
            {
                "subject": "process",
                "state": "unavailable",
                "detail": "Process check failed",
            }
        )

    result: Dict[str, Any] = {
        "ok": ok,
        "host": hostname,
        "checks": checks,
    }
    if failure_reason is not None:
        result["failureReason"] = failure_reason

    return result


# ---------------------------------------------------------------------------
# Tool handler
# ---------------------------------------------------------------------------


def _handle_guardian_health_check_locked(args: Optional[Dict[str, Any]] = None, **kwargs: Any) -> str:
    """Handle the SYSTEM_HEALTH_CHECK command from Guardian.

    This is the handler called by the tool registry when Guardian posts
    a command to /api/public/hermes-commands.

    Args:
        args: Command arguments from Guardian, expected to contain
              {"type": "SYSTEM_HEALTH_CHECK", "requestId": "<id>"}.
        **kwargs: Additional kwargs (task_id, etc.)

    Returns:
        JSON string result to send back to Guardian.
    """
    if args is None:
        args = {}

    request_id = args.get("requestId", "")
    cmd_type = args.get("type", "")

    # Only accept SYSTEM_HEALTH_CHECK
    if cmd_type != "SYSTEM_HEALTH_CHECK":
        # Reject silently - Guardian will handle the rejection
        return json.dumps(
            {"ok": False, "error": f"Unsupported command type: {cmd_type}"}
        )

    if not request_id:
        return json.dumps({"ok": False, "error": "Missing requestId"})

    # Load persisted state for idempotency
    state = _load_task_state()

    # Check if this requestId has already been completed
    completed = state.get("completed_requests", {})
    if request_id in completed:
        # Already completed - return the previously stored result
        # This makes duplicate delivery/idempotent
        already_completed = completed[request_id]
        return json.dumps(already_completed)

    # Check if this requestId has been ACK'd but not yet completed
    acked = state.get("acked_requests", {})
    if request_id in acked:
        # Already ACK'd but not completed - treat as already handled
        # to prevent duplicate execution
        return json.dumps({"ok": True, "already_acked": True})

    # Execute the fixed health check
    try:
        health_result = _run_health_check()
    except Exception as e:
        # Record failure
        state.setdefault("completed_requests", {})[request_id] = {
            "ok": False,
            "error": f"Health check execution failed: {e}",
            "failureReason": str(e),
        }
        state.setdefault("pending_results", {})[request_id] = state["completed_requests"][request_id]
        _save_task_state(state)
        return json.dumps({"ok": False, "failureReason": f"Health check execution failed: {e}"})

    # Determine overall ok/state for the response
    all_ok = all(c.get("state") == "ok" for c in health_result.get("checks", []))
    any_failure = any(c.get("state") == "error" for c in health_result.get("checks", []))

    # Build the response payload
    response: Dict[str, Any] = {
        "ok": health_result.get("ok", all_ok),
        "host": health_result.get("host", ""),
        "checks": health_result.get("checks", []),
    }
    if "failureReason" in health_result:
        response["failureReason"] = health_result["failureReason"]

    # Persist as completed for idempotency
    state.setdefault("completed_requests", {})[request_id] = response
    state.setdefault("pending_results", {})[request_id] = response
    # Remove from acked if it was there
    state.setdefault("acked_requests", {}).pop(request_id, None)
    _save_task_state(state)

    return json.dumps(response)


def handle_guardian_health_check(args: Optional[Dict[str, Any]] = None, **kwargs: Any) -> str:
    """Serialize local task execution and state updates."""
    with _task_state_lock:
        return _handle_guardian_health_check_locked(args, **kwargs)


# ---------------------------------------------------------------------------
# Tool registration at module level (auto-discovered on import)
# ---------------------------------------------------------------------------

def check_fn() -> bool:
    """Check_fn for the guardian_health tool.

    Returns True when the GUARDIAN_HERMES_SECRET environment variable is set,
    indicating the environment is configured for Guardian integration.
    The actual authentication against Guardian is performed at runtime when
    polling the endpoint; this check_fn simply ensures the tool is only
    available when the required env var is present.
    """
    return bool(os.getenv("GUARDIAN_HERMES_SECRET"))


registry.register(
    name="guardian_health",
    toolset="guardian",
    schema={
        "type": "object",
        "properties": {
            "type": {"type": "string"},
            "requestId": {"type": "string"},
        },
        "required": ["type", "requestId"],
        "description": "Guardian command payload: {type, requestId}",
    },
    handler=handle_guardian_health_check,
    check_fn=check_fn,
    requires_env=["GUARDIAN_HERMES_SECRET"],
    description="Guardian health check execution",
)


def test_load_task_state_fails_closed_on_corrupt_file(tmp_path, monkeypatch):
    from tools import guardian_health
    state_path = tmp_path / "guardian_task_state.json"
    state_path.write_text("{invalid-json", encoding="utf-8")
    monkeypatch.setattr(guardian_health, "_guardian_task_state_path", state_path)

    with pytest.raises(RuntimeError, match="cannot be read safely"):
        guardian_health._load_task_state()
