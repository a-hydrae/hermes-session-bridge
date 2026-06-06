# Hermes Session Bridge Plugin

This Hermes plugin exposes native Hermes tools that call the self-hosted Bridge API directly.

## Configuration

Set these in the Hermes environment for the target user:

```bash
export HERMES_SESSION_BRIDGE_API_URL="http://127.0.0.1:8080"
export HERMES_SESSION_BRIDGE_API_TOKEN="<secure-token>"
export HERMES_SESSION_BRIDGE_ADMIN_TOKEN="<secure-admin-token>"
```

`BRIDGE_API_URL`, `BRIDGE_API_TOKEN`, and `BRIDGE_ADMIN_TOKEN` are accepted as fallback names.

## Tools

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

Tool handlers return JSON strings and redact secret-like keys before returning output to Hermes.

For first setup, run `browser_bridge_setup_generate_tokens` from Hermes to generate token values.
