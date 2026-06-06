#!/usr/bin/env python3
"""Smoke-check native Hermes plugin registration without a Hermes runtime."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


PLUGIN_DIR = Path(__file__).resolve().parents[1] / ".hermes" / "plugins" / "hermes-session-bridge"


class FakeContext:
    def __init__(self) -> None:
        self.tools: dict[str, object] = {}

    def register_tool(self, name: str, **kwargs: object) -> None:
        self.tools[name] = kwargs


def main() -> None:
    spec = importlib.util.spec_from_file_location(
        "hermes_session_bridge_plugin",
        PLUGIN_DIR / "__init__.py",
        submodule_search_locations=[str(PLUGIN_DIR)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load plugin module spec.")

    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    ctx = FakeContext()
    module.register(ctx)

    required = {
        "browser_bridge_status",
        "browser_bridge_setup_generate_tokens",
        "browser_bridge_setup_wizard",
        "browser_bridge_admin_token_rotate",
        "browser_bridge_pairing_list",
        "browser_bridge_pairing_approve",
        "browser_bridge_pairing_deny",
        "browser_bridge_pairing_remove",
        "browser_bridge_session_list",
        "browser_bridge_session_open",
        "browser_bridge_navigate",
        "browser_bridge_get_page",
        "browser_bridge_click",
        "browser_bridge_type",
        "browser_bridge_press",
        "browser_bridge_select",
        "browser_bridge_screenshot",
        "browser_bridge_session_revoke",
        "browser_bridge_session_remove",
    }
    missing = sorted(required.difference(ctx.tools))
    if missing:
        raise AssertionError(f"Missing plugin tools: {missing}")

    print(f"ok: registered {len(ctx.tools)} plugin tools")


if __name__ == "__main__":
    main()
