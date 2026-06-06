"""Tool handlers for the Hermes Session Bridge plugin."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .client import (
    BridgeApiError,
    BridgeClient,
    default_bridge_project_path,
    default_writable_hermes_env_path,
    generate_secret,
    load_env_file,
    load_config,
    redact_secrets,
    run_bridge_compose,
    upsert_env_values,
)


def _client(args: dict | None = None) -> BridgeClient:
    return BridgeClient(load_config(args))


def _result(payload: dict[str, Any]) -> str:
    return json.dumps(redact_secrets(payload), ensure_ascii=False, indent=2)


def _ok(payload: Any) -> str:
    return _result({"success": True, "result": payload})


def _error(message: str, **extra: Any) -> str:
    payload = {"success": False, "error": message}
    payload.update(extra)
    return _result(payload)


def _run(args: dict, operation) -> str:
    try:
        return _ok(operation(_client(args)))
    except BridgeApiError as exc:
        return _error(str(exc), status=exc.status, payload=exc.payload)
    except ValueError as exc:
        return _error(str(exc))
    except Exception as exc:
        return _error(f"Unexpected plugin error: {exc}")


def handle_status(args: dict, **kwargs) -> str:
    try:
        config = load_config(args)
        health = BridgeClient(config).health()
        return _result(
            {
                "success": True,
                "bridge_api_url": config["api_url"].rstrip("/"),
                "api_access_configured": bool(config["token"]),
                "admin_access_configured": bool(config["admin_token"]),
                "bridge_api_url_source": config["api_url_source"],
                "api_access_source": config["token_source"],
                "admin_access_source": config["admin_token_source"],
                "health": health,
            }
        )
    except BridgeApiError as exc:
        return _error(str(exc), status=exc.status, payload=exc.payload)
    except Exception as exc:
        return _error(f"Unexpected plugin error: {exc}")


def handle_setup_generate_tokens(args: dict, **kwargs) -> str:
    api_url = args.get("bridge_api_url") or "http://127.0.0.1:8080"
    api_token = generate_secret()
    admin_token = generate_secret()
    values = {
        "HERMES_SESSION_BRIDGE_API_URL": api_url,
        "HERMES_SESSION_BRIDGE_API_TOKEN": api_token,
        "HERMES_SESSION_BRIDGE_ADMIN_TOKEN": admin_token,
    }
    write_env = bool(args.get("write_hermes_env"))
    env_path = Path(args["env_path"]).expanduser() if args.get("env_path") else default_writable_hermes_env_path()
    written = False

    if write_env:
        try:
            upsert_env_values(env_path, values)
            written = True
        except Exception as exc:
            return _error(f"Could not update Hermes env file: {exc}", env_path=str(env_path))

    payload = {
        "success": True,
        "result": {
            "bridge_api_url": api_url,
            "hermes_env_path": str(env_path),
            "hermes_env_written": written,
            "env": values,
            "docker_compose_env": {
                "BRIDGE_API_TOKEN": api_token,
                "BRIDGE_ADMIN_TOKEN": admin_token,
            },
            "warning": "The alpha session_cookie profile is dangerous. Run the Bridge API only on infrastructure you control.",
            "note": "Raw tokens are shown only in this setup response. Store them in your local env files before starting the Bridge API.",
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def handle_setup_wizard(args: dict, **kwargs) -> str:
    api_url = args.get("bridge_api_url") or "http://127.0.0.1:8080"
    bridge_project_path = (
        Path(args["bridge_project_path"]).expanduser()
        if args.get("bridge_project_path")
        else default_bridge_project_path()
    )
    hermes_env_path = (
        Path(args["hermes_env_path"]).expanduser()
        if args.get("hermes_env_path")
        else default_writable_hermes_env_path()
    )
    bridge_env_path = (
        Path(args["bridge_env_path"]).expanduser()
        if args.get("bridge_env_path")
        else bridge_project_path / ".env"
    )
    write_files = args.get("write_files", True) is not False
    restart_bridge_api = bool(args.get("restart_bridge_api"))
    build_bridge_api = args.get("build_bridge_api", True) is not False

    hermes_env = load_env_file(hermes_env_path)
    bridge_env = load_env_file(bridge_env_path)
    api_token = first_non_empty(
        args.get("bridge_api_token"),
        hermes_env.get("HERMES_SESSION_BRIDGE_API_TOKEN"),
        hermes_env.get("BRIDGE_API_TOKEN"),
        bridge_env.get("BRIDGE_API_TOKEN"),
    )
    admin_token = first_non_empty(
        args.get("bridge_admin_token"),
        hermes_env.get("HERMES_SESSION_BRIDGE_ADMIN_TOKEN"),
        hermes_env.get("BRIDGE_ADMIN_TOKEN"),
        bridge_env.get("BRIDGE_ADMIN_TOKEN"),
    )
    generated: dict[str, str] = {}

    if not api_token:
        api_token = generate_secret()
        generated["BRIDGE_API_TOKEN"] = api_token

    if not admin_token:
        admin_token = generate_secret()
        generated["BRIDGE_ADMIN_TOKEN"] = admin_token

    hermes_values = {
        "HERMES_SESSION_BRIDGE_API_URL": api_url,
        "HERMES_SESSION_BRIDGE_API_TOKEN": api_token,
        "HERMES_SESSION_BRIDGE_ADMIN_TOKEN": admin_token,
    }
    bridge_values = {
        "BRIDGE_HOST": bridge_env.get("BRIDGE_HOST") or "0.0.0.0",
        "BRIDGE_PORT": bridge_env.get("BRIDGE_PORT") or "8080",
        "BRIDGE_DEFAULT_TTL_MINUTES": bridge_env.get("BRIDGE_DEFAULT_TTL_MINUTES") or "",
        "BRIDGE_MAX_TTL_MINUTES": bridge_env.get("BRIDGE_MAX_TTL_MINUTES") or "120",
        "BRIDGE_API_TOKEN": api_token,
        "BRIDGE_ADMIN_TOKEN": admin_token,
        "BRIDGE_SESSION_DATABASE_PATH": bridge_env.get("BRIDGE_SESSION_DATABASE_PATH") or "/data/session-bridge.sqlite",
        "BRIDGE_ALLOW_UNPROTECTED_ADMIN": "false",
        "BRIDGE_ENABLE_DOCS": bridge_env.get("BRIDGE_ENABLE_DOCS") or "false",
        "BRIDGE_CORS_ALLOWED_ORIGINS": bridge_env.get("BRIDGE_CORS_ALLOWED_ORIGINS") or "*",
    }

    writes: list[dict[str, Any]] = []
    if write_files:
        upsert_env_values(hermes_env_path, hermes_values)
        upsert_env_values(bridge_env_path, bridge_values)
        writes.extend(
            [
                {"path": str(hermes_env_path), "updated": True},
                {"path": str(bridge_env_path), "updated": True},
            ]
        )

    compose_result = None
    if restart_bridge_api:
        compose_result = run_bridge_compose(bridge_project_path, build=build_bridge_api)

    verification = verify_setup(api_url, api_token, admin_token)

    result = {
        "bridge_project_path": str(bridge_project_path),
        "bridge_api_url": api_url,
        "hermes_env_path": str(hermes_env_path),
        "bridge_env_path": str(bridge_env_path),
        "files": writes,
        "generated": generated,
        "compose": compose_result,
        "verification": verification,
        "next_steps": setup_next_steps(write_files, restart_bridge_api, verification),
        "warning": "The alpha session_cookie profile is dangerous. Run the Bridge API only on infrastructure you control.",
    }
    return json.dumps({"success": True, "result": result}, ensure_ascii=False, indent=2)


def handle_admin_token_rotate(args: dict, **kwargs) -> str:
    try:
        config = load_config(args)
        result = BridgeClient(config).rotate_admin_token()
        admin_token = result.get("adminToken")

        if args.get("write_hermes_env") and admin_token:
            env_path = Path(args["env_path"]).expanduser() if args.get("env_path") else default_writable_hermes_env_path()
            upsert_env_values(env_path, {"HERMES_SESSION_BRIDGE_ADMIN_TOKEN": admin_token})
            result["hermesEnvPath"] = str(env_path)
            result["hermesEnvWritten"] = True

        result["note"] = (
            "Raw adminToken is shown only in this response. Update Bridge Admin UI, Hermes env, "
            "and any other local admin clients that use the previous token."
        )
        return json.dumps({"success": True, "result": result}, ensure_ascii=False, indent=2)
    except BridgeApiError as exc:
        return _error(str(exc), status=exc.status, payload=exc.payload)
    except Exception as exc:
        return _error(f"Unexpected plugin error: {exc}")


def verify_setup(api_url: str, api_token: str, admin_token: str) -> dict[str, Any]:
    config = {
        "api_url": api_url.rstrip("/") + "/",
        "token": api_token,
        "admin_token": admin_token,
        "timeout_seconds": 5.0,
    }
    client = BridgeClient(config)
    output: dict[str, Any] = {
        "health": {"ok": False},
        "admin": {"ok": False},
    }

    try:
        output["health"] = {"ok": True, "response": client.health()}
    except BridgeApiError as exc:
        output["health"] = {"ok": False, "error": str(exc), "status": exc.status, "payload": exc.payload}

    try:
        output["admin"] = {"ok": True, "response": client.admin_status()}
    except BridgeApiError as exc:
        output["admin"] = {"ok": False, "error": str(exc), "status": exc.status, "payload": exc.payload}

    return output


def setup_next_steps(write_files: bool, restart_bridge_api: bool, verification: dict[str, Any]) -> list[str]:
    steps: list[str] = []

    if write_files:
        steps.append("Restart Hermes if it does not reload .env values automatically.")

    if not restart_bridge_api:
        steps.append("Start or restart Bridge API with: docker compose up --build bridge-api -d")

    if not verification["health"]["ok"]:
        steps.append("Bridge API health check is not reachable yet; start Bridge API and run browser_bridge_status.")
    elif not verification["admin"]["ok"]:
        steps.append("Bridge API is reachable but admin verification failed; restart Bridge API so it reads the updated .env.")
    else:
        steps.append("Bridge API health and admin token verification passed.")

    steps.append("Build the extension with make extension-build, then load apps/extension/dist in Chromium Developer mode.")
    return steps


def first_non_empty(*values: Any) -> str:
    for value in values:
        if value:
            return str(value)
    return ""


def handle_pairing_list(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.list_pairings())


def handle_pairing_approve(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.approve_pairing(args["pairing_id"]))


def handle_pairing_deny(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.deny_pairing(args["pairing_id"]))


def handle_pairing_remove(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.remove_pairing(args["pairing_id"]))


def handle_session_list(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.list_sessions())


def handle_session_open(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.open_session(args["session_id"], args["url"]))


def handle_browser_navigate(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.navigate(args["session_id"], args["url"]))


def handle_browser_get_page(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.get_page(args["session_id"]))


def handle_browser_click(args: dict, **kwargs) -> str:
    return _run(
        args,
        lambda client: client.action(
            args["session_id"],
            {"type": "click", "target": _target(args)},
        ),
    )


def handle_browser_type(args: dict, **kwargs) -> str:
    return _run(
        args,
        lambda client: client.action(
            args["session_id"],
            {"type": "type", "target": _target(args), "text": args["text"]},
        ),
    )


def handle_browser_press(args: dict, **kwargs) -> str:
    return _run(
        args,
        lambda client: client.action(args["session_id"], {"type": "press", "key": args["key"]}),
    )


def handle_browser_select(args: dict, **kwargs) -> str:
    return _run(
        args,
        lambda client: client.action(
            args["session_id"],
            {"type": "select", "target": _target(args), "value": args["value"]},
        ),
    )


def handle_browser_screenshot(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.screenshot(args["session_id"]))


def handle_session_revoke(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.revoke_session(args["session_id"]))


def handle_session_remove(args: dict, **kwargs) -> str:
    return _run(args, lambda client: client.remove_session(args["session_id"]))


def _target(args: dict) -> dict[str, str]:
    selector = args.get("selector")
    if selector:
        return {"selector": selector}
    element_id = args.get("element_id")
    if not element_id:
        raise ValueError("Either element_id or selector is required.")
    return {"elementId": element_id}
