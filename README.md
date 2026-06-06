# Hermes Session Bridge

Share an authenticated browser session with your self-hosted Hermes agent.

Hermes Session Bridge is an unofficial community plugin and companion browser extension for [Hermes Agent](https://hermes-agent.nousresearch.com/). It is not affiliated with, endorsed by, or maintained by Nous Research.

## What It Does

Hermes Session Bridge connects three pieces:

- a Chromium extension installed by the user;
- a self-hosted Bridge API and Docker browser runtime;
- a native Hermes plugin that talks to the Bridge API.

The extension lets the user explicitly share the current authenticated browser context with their own Bridge API. Hermes can then use native `browser_bridge_*` tools to open that shared session in the Docker browser runtime, read page snapshots, navigate within scope, and perform browser actions.

## Use Cases

Hermes Session Bridge is useful when you want a self-hosted AI agent to help with browser-based workflows that require an existing login, without sharing account passwords.

Common examples include checking dashboards, reviewing account pages, navigating authenticated web apps, and collecting information from websites the user is already allowed to access.

## What It Does Not Do

- It does not manage or ask for account passwords.
- It does not expose raw cookies as Hermes tool output.
- It does not guarantee support for every website.
- It does not yet provide read-only or guided modes.
- It does not yet provide granular approval for sensitive actions such as submit, payments, deletions, or irreversible account changes.

## Alpha Use Profile

This alpha release ships with one use profile: `dangerous`.

A use profile describes what kind of browser access the user is sharing with Hermes. In this alpha, the extension can share session material from a browser where the user is already logged in. The user's own Bridge API and Docker browser runtime may then act with that authenticated session until the session is revoked, removed, or expires through an optional TTL.

Use this profile only on infrastructure you control.

## Components

```text
apps/
  bridge_api_python/
                  Self-hosted HTTP API and session vault boundary.
  extension/      Chromium Manifest V3 extension.
packages/
  shared/         Development-time shared contracts and redaction helpers.
.hermes/
  plugins/        Native Hermes plugin scaffold.
docs/             Public architecture, security, usage, and development docs.
```

## Quickstart

Clone the repository, then run the installer:

```bash
git clone <repository-url> hermes-session-bridge
cd hermes-session-bridge
./scripts/install.sh
```

Enable the native Hermes plugin:

```bash
hermes plugins enable hermes-session-bridge
```

Ask Hermes to run the setup wizard:

```text
browser_bridge_setup_wizard
```

Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select:

```text
apps/extension/dist
```

Configure the extension with your Bridge API URL, for example:

```text
http://127.0.0.1:8080
```

Then ask Hermes to verify:

```text
browser_bridge_status
```

`browser_bridge_setup_wizard` can generate missing tokens, write the Hermes and Bridge API `.env` files, optionally restart Bridge API, and verify health/admin access.

## Browser Extension Flow

The Chromium extension keeps the user in control of the local browser handoff.

### Settings

Configure the Bridge API URL, review the current origin, and choose optional TTL/subdomain settings.

![Hermes Session Bridge extension settings](docs/assets/extension-settings.svg)

### Pairing

When session sharing is enabled for the first time, the extension creates a pairing request. Hermes must approve it before the extension receives its local extension token.

![Hermes Session Bridge extension pairing state](docs/assets/extension-pairing.svg)

### Revocation

The extension shows shared sessions for the current origin and lets the user revoke access from the browser side.

![Hermes Session Bridge extension revoke state](docs/assets/extension-revoke.svg)

## Example Hermes Flow

The exact Hermes UI may vary. The flow below shows the expected interaction pattern.

```text
User
I enabled sharing on https://github.com. Check pending pairings.

Hermes
I found one pending pairing:
- origin: https://github.com
- pairing id: pair_...
- verification code: 345182

User
Approve pairing 345182.

Hermes
Pairing approved. The extension can now create the shared session.

User
List browser bridge sessions.

Hermes
I found one active session:
- session id: sess_...
- origin: https://github.com
- profile: session_cookie
- browser status: closed

User
Open the session and inspect the current page.

Hermes
The session is open. Current page:
- URL: https://github.com/...
- title: GitHub
- visible text and page elements are available.

User
Navigate within GitHub to the repositories page.

Hermes
Navigation completed within the approved origin scope.

User
Revoke the session.

Hermes
Session revoked. Stored session material was cleared and the browser runtime was closed.
```

## Manual Smoke Test

GitHub is the recommended first test target.

1. Log in to a test GitHub account in the host Chromium browser.
2. Open GitHub and enable the extension sharing switch.
3. Ask Hermes to list pending browser bridge pairings.
4. Approve the pending pairing from Hermes.
5. Let the extension create the session.
6. Ask Hermes to list browser bridge sessions.
7. Ask Hermes to open the session and get the current page.

Use only non-destructive actions during alpha testing.

See [docs/manual-smoke-test.md](docs/manual-smoke-test.md) for the full flow and expected results.

## Security Position

The default deployment is self-hosted. Session material must stay inside infrastructure controlled by the user and must never be returned to Hermes as raw tool output or sent directly to the LLM prompt.

Use this project only with accounts, systems, and sessions that you own or are explicitly authorized to access. Do not use it for phishing, credential theft, session hijacking, unauthorized access, or bypassing access controls.

See [docs/security.md](docs/security.md).

## Known Limitations

- Some sites may not work.
- Some apps may require manual login.
- Some sites may block browser automation.
- The public API and install flow may change during alpha.

## Development

Run local checks through the Makefile:

```bash
make doctor
make check
make test
make build
make docker-build
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- Read-only mode.
- Guided mode.
- Stronger user approvals.
- Chrome Web Store policy evaluation.
- Broader site compatibility.
