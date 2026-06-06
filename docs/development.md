# Development

## Prerequisites

- Docker with Docker Compose
- Python 3 for Hermes plugin checks

For a full local install flow from a fresh clone:

```bash
./scripts/install.sh
```

Node.js, Corepack, and pnpm are only needed when developing or rebuilding the extension/TypeScript packages:

```bash
corepack enable
corepack prepare pnpm@9.15.4 --activate
corepack pnpm install
```

## Bridge API

Run the Bridge API locally:

```bash
cp .env.example .env
# Replace BRIDGE_API_TOKEN and BRIDGE_ADMIN_TOKEN with generated values.
docker compose up --build bridge-api
```

Health check:

```bash
curl http://127.0.0.1:8080/healthz
```

## Extension Build

The public package includes a prebuilt unpacked extension at `apps/extension/dist`.

When changing extension source code, rebuild it with:

```bash
corepack pnpm --filter @hermes-session-bridge/extension build
```

Then load `apps/extension/dist` as an unpacked extension in a Chromium-based browser.

## Hermes Plugin

Compile the plugin Python files:

```bash
python3 -m py_compile \
  .hermes/plugins/hermes-session-bridge/__init__.py \
  .hermes/plugins/hermes-session-bridge/client.py \
  .hermes/plugins/hermes-session-bridge/tools.py \
  .hermes/plugins/hermes-session-bridge/schemas.py
```

Configure Hermes with:

```bash
export HERMES_SESSION_BRIDGE_API_URL=http://127.0.0.1:8080
export HERMES_SESSION_BRIDGE_API_TOKEN=<secure-token>
export HERMES_SESSION_BRIDGE_ADMIN_TOKEN=<secure-admin-token>
```

Then verify from Hermes:

```text
browser_bridge_status
```

## Manual Local Flow

1. Start the Bridge API.
2. Load `apps/extension/dist` as an unpacked extension.
3. Configure the extension with the Bridge API URL.
4. Open a real site where the user is already authenticated.
5. Enable `Session sharing` from the extension popup.
6. Approve the pending pairing from Hermes.
7. The popup should list the shared session and allow revocation.
8. Use Hermes `browser_bridge_*` tools to list, open, inspect, and revoke the shared session.

## Browser Runtime

The Bridge API uses Playwright-backed Chromium execution that:

- starts the browser runtime on demand when Hermes opens a session;
- starts an isolated browser context per session;
- injects session material into that context;
- returns accessibility/page snapshots;
- executes click/type/press actions;
- keeps the context alive while the session remains active;
- closes and wipes runtime state on revoke, remove, optional TTL expiry, or Bridge API shutdown.

There is no idle timeout. Periodic Hermes checks can reuse the same active session until the user revokes/removes it or an optional TTL expires.

In Docker, the API image is based on the official Playwright image so Chromium and its OS dependencies are already present.

## Unified Checks

Use the Makefile entrypoints:

```bash
make doctor
make check
make test
make build
make docker-build
```
