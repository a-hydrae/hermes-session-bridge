# Architecture

Hermes Session Bridge has four public components:

```text
Chromium Extension
  -> self-hosted Bridge API
  -> session vault + Docker browser runtime
  -> native Hermes plugin
```

## Chromium Extension

The extension is installed by the user in a Chromium-based browser.

Responsibilities:

- configure the user's Bridge API URL;
- create a pairing request;
- show the current origin and dangerous-profile warning;
- share the current authenticated browser context only after explicit user action;
- allow user-side revocation.

The extension does not talk to third-party infrastructure by default.

## Bridge API

The Bridge API is the trust boundary. It must run on infrastructure controlled by the user.

Responsibilities:

- authenticate the extension and automation clients;
- receive session exports from the extension;
- validate profile, origin, and optional TTL;
- store session material in the session vault;
- expose session and browser automation endpoints to the Hermes plugin;
- orchestrate the Docker browser runtime;
- handle revoke, remove, expiry, and cleanup.

## Session Vault

Responsibilities:

- store session material as operational secrets;
- prevent raw values from appearing in logs or API responses;
- apply optional TTL when requested;
- delete session secrets when revoked or removed.

The current implementation uses SQLite with encrypted session payloads.

## Docker Browser Runtime

Responsibilities:

- start Chromium on demand when Hermes opens a shared session;
- start an isolated Chromium browser context for each shared session;
- open URLs within the session scope;
- execute browser actions requested by Hermes;
- return page snapshots, screenshot references, and action results without exposing raw session material;
- keep the context alive while the session remains active;
- close runtime state on revoke, remove, optional TTL expiry, or Bridge API shutdown.

The runtime does not use an idle timeout.

## Native Hermes Plugin

Responsibilities:

- expose `browser_bridge_*` tools to Hermes;
- call the Bridge API directly;
- redact sensitive output;
- provide setup/status/pairing/session/browser operations.

## MVP Flow

```text
1. User installs the Chromium extension.
2. User runs the self-hosted Bridge API.
3. User installs and enables the native Hermes plugin.
4. Extension creates a pending pairing request.
5. Hermes approves the pairing.
6. User enables session sharing on an authenticated page.
7. Bridge API creates a shared session.
8. Hermes lists and opens the session through the native plugin.
9. Hermes reads page state or performs user-approved actions.
10. User or Hermes revokes/removes the session.
```

## Non-Goal For Alpha

A third-party hosted Bridge API that receives user session material is not the default model and is not the recommended alpha deployment.
