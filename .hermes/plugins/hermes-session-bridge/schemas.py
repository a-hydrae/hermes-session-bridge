"""Tool schemas for the Hermes Session Bridge plugin."""

OPTIONAL_CONFIG = {
    "bridge_api_url": {
        "type": "string",
        "description": "Optional Bridge API base URL override. Defaults to HERMES_SESSION_BRIDGE_API_URL or http://127.0.0.1:8080.",
    },
    "bridge_api_token": {
        "type": "string",
        "description": "Optional Bridge API bearer token override. Prefer environment variables.",
    },
    "bridge_admin_token": {
        "type": "string",
        "description": "Optional Bridge admin bearer token override for pairing and admin queue tools. Prefer environment variables.",
    },
    "timeout_seconds": {
        "type": "number",
        "description": "Optional request timeout. Defaults to 30 seconds.",
    },
}


def _schema(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    props = dict(properties)
    props.update(OPTIONAL_CONFIG)
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": props,
            "required": required or [],
        },
    }


SESSION_ID = {
    "type": "string",
    "description": "Opaque session id returned by browser_bridge_session_list.",
}

PAIRING_ID = {
    "type": "string",
    "description": "Opaque pairing id returned by browser_bridge_pairing_list.",
}

URL = {
    "type": "string",
    "description": "Absolute URL inside the shared session scope.",
}

ELEMENT_ID = {
    "type": "string",
    "description": "Element id returned by browser_bridge_get_page.",
}

SELECTOR = {
    "type": "string",
    "description": "Optional CSS selector fallback. Prefer element_id from browser_bridge_get_page.",
}

BROWSER_BRIDGE_STATUS = _schema(
    "browser_bridge_status",
    "Check Bridge API reachability and whether this Hermes plugin has an automation token configured.",
    {},
)

BROWSER_BRIDGE_SETUP_GENERATE_TOKENS = {
    "name": "browser_bridge_setup_generate_tokens",
    "description": "Generate Bridge API and admin tokens for initial setup. Optionally writes Hermes plugin env values to the local Hermes .env file.",
    "parameters": {
        "type": "object",
        "properties": {
            "bridge_api_url": {
                "type": "string",
                "description": "Bridge API base URL to store for Hermes. Defaults to http://127.0.0.1:8080.",
            },
            "write_hermes_env": {
                "type": "boolean",
                "description": "When true, write generated Hermes values to the selected Hermes .env file.",
            },
            "env_path": {
                "type": "string",
                "description": "Optional Hermes .env path override. Defaults to $HERMES_HOME/.env or ~/.hermes/.env.",
            },
        },
        "required": [],
    },
}

BROWSER_BRIDGE_SETUP_WIZARD = {
    "name": "browser_bridge_setup_wizard",
    "description": "Run the guided local setup: generate missing secrets, write Hermes and Bridge API .env files, optionally restart Bridge API, and verify health/admin access.",
    "parameters": {
        "type": "object",
        "properties": {
            "bridge_api_url": {
                "type": "string",
                "description": "Bridge API base URL to configure. Defaults to http://127.0.0.1:8080.",
            },
            "bridge_api_token": {
                "type": "string",
                "description": "Optional existing Bridge API token. If omitted, the wizard reuses local env values or generates one.",
            },
            "bridge_admin_token": {
                "type": "string",
                "description": "Optional existing Bridge admin token. If omitted, the wizard reuses local env values or generates one.",
            },
            "bridge_project_path": {
                "type": "string",
                "description": "Path to the cloned Hermes Session Bridge repository. Defaults to the detected bundled project path.",
            },
            "hermes_env_path": {
                "type": "string",
                "description": "Optional Hermes .env path override. Defaults to $HERMES_HOME/.env or ~/.hermes/.env.",
            },
            "bridge_env_path": {
                "type": "string",
                "description": "Optional Bridge API .env path override. Defaults to <bridge_project_path>/.env.",
            },
            "write_files": {
                "type": "boolean",
                "description": "When true, write Hermes and Bridge API .env files. Defaults to true.",
            },
            "restart_bridge_api": {
                "type": "boolean",
                "description": "When true, run docker compose up --build bridge-api -d from bridge_project_path.",
            },
            "build_bridge_api": {
                "type": "boolean",
                "description": "When restart_bridge_api is true, include --build. Defaults to true.",
            },
        },
        "required": [],
    },
}

BROWSER_BRIDGE_ADMIN_TOKEN_ROTATE = _schema(
    "browser_bridge_admin_token_rotate",
    "Rotate the Bridge admin token. The new raw token is returned once; optionally write it to the local Hermes .env file.",
    {
        "write_hermes_env": {
            "type": "boolean",
            "description": "When true, update HERMES_SESSION_BRIDGE_ADMIN_TOKEN in the selected Hermes .env file.",
        },
        "env_path": {
            "type": "string",
            "description": "Optional Hermes .env path override. Defaults to $HERMES_HOME/.env or ~/.hermes/.env.",
        },
    },
)

BROWSER_BRIDGE_PAIRING_LIST = _schema(
    "browser_bridge_pairing_list",
    "List pending or denied browser extension pairing challenges awaiting Hermes/admin action.",
    {},
)

BROWSER_BRIDGE_PAIRING_APPROVE = _schema(
    "browser_bridge_pairing_approve",
    "Approve a pending browser extension pairing challenge.",
    {"pairing_id": PAIRING_ID},
    ["pairing_id"],
)

BROWSER_BRIDGE_PAIRING_DENY = _schema(
    "browser_bridge_pairing_deny",
    "Deny a pending browser extension pairing challenge. The extension should switch sharing off after denial.",
    {"pairing_id": PAIRING_ID},
    ["pairing_id"],
)

BROWSER_BRIDGE_PAIRING_REMOVE = _schema(
    "browser_bridge_pairing_remove",
    "Remove a pairing challenge from the admin queue. Pending challenges are denied before removal by the Bridge API.",
    {"pairing_id": PAIRING_ID},
    ["pairing_id"],
)

BROWSER_BRIDGE_SESSION_LIST = _schema(
    "browser_bridge_session_list",
    "List active browser sessions shared with Hermes. Cookie values are never returned.",
    {},
)

BROWSER_BRIDGE_SESSION_OPEN = _schema(
    "browser_bridge_session_open",
    "Open or attach a Docker Chromium runtime for a shared browser session.",
    {"session_id": SESSION_ID, "url": URL},
    ["session_id", "url"],
)

BROWSER_BRIDGE_NAVIGATE = _schema(
    "browser_bridge_navigate",
    "Navigate the Docker browser inside the session origin/subdomain scope.",
    {"session_id": SESSION_ID, "url": URL},
    ["session_id", "url"],
)

BROWSER_BRIDGE_GET_PAGE = _schema(
    "browser_bridge_get_page",
    "Return sanitized visible page text plus interactive element ids for a shared session.",
    {"session_id": SESSION_ID},
    ["session_id"],
)

BROWSER_BRIDGE_CLICK = _schema(
    "browser_bridge_click",
    "Click an element in the shared browser. Use element_id from browser_bridge_get_page unless an explicit selector is needed.",
    {"session_id": SESSION_ID, "element_id": ELEMENT_ID, "selector": SELECTOR},
    ["session_id"],
)

BROWSER_BRIDGE_TYPE = _schema(
    "browser_bridge_type",
    "Type text into an element in the shared browser. Use only after the user has shared a session for that origin.",
    {
        "session_id": SESSION_ID,
        "element_id": ELEMENT_ID,
        "selector": SELECTOR,
        "text": {"type": "string", "description": "Text to type."},
    },
    ["session_id", "text"],
)

BROWSER_BRIDGE_PRESS = _schema(
    "browser_bridge_press",
    "Press a key in the shared browser, for example Enter, Escape, Tab, ArrowDown.",
    {
        "session_id": SESSION_ID,
        "key": {"type": "string", "description": "Playwright key name, for example Enter."},
    },
    ["session_id", "key"],
)

BROWSER_BRIDGE_SELECT = _schema(
    "browser_bridge_select",
    "Select an option in a select element in the shared browser.",
    {
        "session_id": SESSION_ID,
        "element_id": ELEMENT_ID,
        "selector": SELECTOR,
        "value": {"type": "string", "description": "Option value or label to select."},
    },
    ["session_id", "value"],
)

BROWSER_BRIDGE_SCREENSHOT = _schema(
    "browser_bridge_screenshot",
    "Capture a screenshot reference for the current shared browser page.",
    {"session_id": SESSION_ID},
    ["session_id"],
)

BROWSER_BRIDGE_SESSION_REVOKE = _schema(
    "browser_bridge_session_revoke",
    "Revoke a shared browser session and close its runtime. The session remains visible as revoked.",
    {"session_id": SESSION_ID},
    ["session_id"],
)

BROWSER_BRIDGE_SESSION_REMOVE = _schema(
    "browser_bridge_session_remove",
    "Remove a session row from the local admin vault. Active sessions are revoked first.",
    {"session_id": SESSION_ID},
    ["session_id"],
)
