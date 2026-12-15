"""Focused tests for the bond_revenue tool.

Tests the full lead lifecycle pipeline: traffic -> enquiry -> lead ->
validation -> qualification -> deduplication -> accept/reject ->
delivery -> customer acceptance -> revenue -> feedback -> optimisation.

£35 per accepted qualified lead.

Environment gating: check_fn requires BOND_API_KEY set.
"""

import json
import os
import sys

import pytest


def _ensure_cwd():
    """Ensure we're running from the hermes-agent repository directory."""
    target = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.getcwd() != target:
        os.chdir(target)


_ensure_cwd()


# ---------------------------------------------------------------------------
# Helpers (import tool inside test functions to avoid module-level issues)
# ---------------------------------------------------------------------------

def _set_bond_key():
    """Set BOND_API_KEY in the current process."""
    os.environ["BOND_API_KEY"] = "test-bond-key-123"


def _clear_bond_key():
    """Clear BOND_API_KEY from the current process."""
    os.environ.pop("BOND_API_KEY", None)


def _ensure_bond_tool():
    """Ensure the bond_revenue tool is registered and available.

    Must be called after _set_bond_key() so the env var is active
    when the module-level registry.register() executes.
    """
    # Clear any cached module to get a fresh registration
    for mod in list(sys.modules.keys()):
        if "bond_revenue_tool" in mod:
            del sys.modules[mod]
    import tools.bond_revenue_tool  # noqa: F811 - triggers registry.register
    from tools.registry import registry
    entry = registry.get_entry("bond_revenue")
    assert entry is not None, "Tool should be registered when BOND_API_KEY is set"
    return entry


def _run_tool(args: dict) -> dict:
    """Run the bond_revenue handler and return the parsed JSON result."""
    from tools.bond_revenue_tool import handle_bond_revenue_tool
    raw = handle_bond_revenue_tool(args)
    return json.loads(raw)


# ---------------------------------------------------------------------------
# A. Create enquiry from traffic
# ---------------------------------------------------------------------------

