# Manual Smoke Test

Use a test GitHub account as the first community smoke test target.

## Preconditions

- Bridge API is running.
- Chromium extension is installed from `apps/extension/dist`.
- Extension Bridge API URL points to the running Bridge API.
- Hermes native plugin is installed and enabled.
- Hermes has `HERMES_SESSION_BRIDGE_API_URL`, `HERMES_SESSION_BRIDGE_API_TOKEN`, and `HERMES_SESSION_BRIDGE_ADMIN_TOKEN` configured.
- The host browser is logged in to GitHub.

From a fresh clone, run `./scripts/install.sh`, enable the plugin, then ask Hermes to run `browser_bridge_setup_wizard` before this test.

## Flow

1. Open GitHub in the host browser.
2. Open the extension popup.
3. Enable the session sharing switch.
4. Ask Hermes to run `browser_bridge_pairing_list`.
5. Ask Hermes to approve the pending pairing with `browser_bridge_pairing_approve`.
6. Wait for the extension to show the shared session.
7. Ask Hermes to run `browser_bridge_session_list`.
8. Ask Hermes to open the session with `browser_bridge_session_open`.
9. Ask Hermes to inspect the page with `browser_bridge_get_page`.
10. Optionally ask Hermes to navigate within GitHub.
11. Optionally test a non-destructive click or typing into a harmless field without submit.
12. Revoke the session with `browser_bridge_session_revoke`.
13. Remove the session row with `browser_bridge_session_remove`.
14. Confirm `browser_bridge_session_list` is empty or contains only expected non-active rows.

## Expected Results

- Pairing list shows one pending challenge for the current GitHub origin.
- After approval, the extension creates a session.
- Session list returns a `sess_...` id without exposing raw cookie values.
- Open/get page returns URL, title, visible text, and sanitized elements.
- Revoke changes session status to `revoked`.
- Remove deletes the session row from the admin vault.

## Reset

Deleting the Bridge API database clears sessions and stored extension pairing credentials. After DB reset, the extension must pair again.
