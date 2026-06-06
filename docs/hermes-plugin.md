# Hermes Native Plugin

The native Hermes plugin is the supported agent integration path. It calls the Bridge API directly and exposes `browser_bridge_*` tools to Hermes.

## Location

This repository includes the plugin at:

```text
.hermes/plugins/hermes-session-bridge
```

The installer copies it into the user's Hermes plugin directory.

## Runtime Configuration

The plugin reads these environment variables from the Hermes process:

```bash
export HERMES_SESSION_BRIDGE_API_URL=http://127.0.0.1:8080
export HERMES_SESSION_BRIDGE_API_TOKEN=<secure-token>
export HERMES_SESSION_BRIDGE_ADMIN_TOKEN=<secure-admin-token>
```

Fallback variable names are also supported:

- `BRIDGE_API_URL`
- `BRIDGE_API_TOKEN`
- `BRIDGE_ADMIN_TOKEN`

The Bridge API requires a non-default automation token. Pairing approval and admin operations also require an admin token.

## Install

From the repository root:

```bash
./scripts/install.sh
hermes plugins enable hermes-session-bridge
```

Then ask Hermes to run:

```text
browser_bridge_setup_wizard
```

The setup wizard can generate missing token values, write Bridge API and Hermes environment files, optionally restart the Bridge API through Docker Compose, and verify health/admin access.

Generated raw token values are shown only when they are generated.

## Tools

The plugin exposes:

- `browser_bridge_status`
- `browser_bridge_setup_generate_tokens`
- `browser_bridge_setup_wizard`
- `browser_bridge_admin_token_rotate`
- `browser_bridge_pairing_list`
- `browser_bridge_pairing_approve`
- `browser_bridge_pairing_deny`
- `browser_bridge_pairing_remove`
- `browser_bridge_session_list`
- `browser_bridge_session_open`
- `browser_bridge_navigate`
- `browser_bridge_get_page`
- `browser_bridge_click`
- `browser_bridge_type`
- `browser_bridge_press`
- `browser_bridge_select`
- `browser_bridge_screenshot`
- `browser_bridge_session_revoke`
- `browser_bridge_session_remove`

Handlers return JSON strings and redact secret-like keys before returning data to Hermes.

## Common Checks

- If `browser_bridge_status` is unavailable, check that the plugin is installed and enabled.
- If status reports the Bridge API as unreachable, verify the Bridge API URL and that the API process is running.
- If status reports missing API access, configure `HERMES_SESSION_BRIDGE_API_TOKEN`.
- If pairing tools return `UNAUTHORIZED`, configure `HERMES_SESSION_BRIDGE_ADMIN_TOKEN`.
- If pairings are empty, confirm the extension points to the same Bridge API URL and the sharing switch is active.
- If a session exists but browser tools fail, open the session first with `browser_bridge_session_open`.
