# Security

Hermes Session Bridge is intentionally self-hosted. The Bridge API and browser runtime receive session material from a browser where the user is already logged in, so they must run only on infrastructure controlled by the user.

The initial `session_cookie` profile is dangerous by design. A valid session cookie can often act as the user without asking for a password or repeating 2FA.

## Trust Boundary

Trusted in the default deployment:

- the user's desktop browser;
- the user-installed Chromium extension;
- the user's self-hosted Bridge API;
- the local session vault;
- the Docker browser runtime controlled by the Bridge API;
- the native Hermes plugin installed by the user.

Not trusted:

- third-party hosted Bridge APIs;
- external log aggregation;
- LLM prompts and transcripts;
- tool output visible to the model;
- unaudited plugins;
- unprotected persistent storage.

## Authentication

The Bridge API uses three token layers:

- extension token: created during pairing and required when the extension creates sessions;
- Bridge API token: required for session listing, browser actions, and automation endpoints;
- admin token: required for pairing approval, pairing denial, pairing removal, session removal, and admin operations.

Default or short token values are rejected at startup. The admin token can be rotated; the new raw value is returned only once, while the Bridge API stores a hash in the local database.

## Secret Handling

Raw cookies, extension tokens, API tokens, admin tokens, and session secrets must not appear in:

- Hermes tool output;
- LLM prompts;
- transcripts;
- application logs;
- readable audit output;
- generic error responses;
- unprotected temporary files.

Hermes may receive page URLs, page titles, visible text, sanitized element metadata, screenshot references, action results, and errors. It must not receive raw session material.

## Session Lifetime

TTL is optional. By default, a session remains valid until the user or Hermes revokes/removes it, so periodic Hermes checks can reuse the same active session.

When TTL is enabled, values lower than 60 minutes are rejected.

The browser runtime starts on demand when Hermes opens a session. It keeps the context alive while the session remains active. There is no idle timeout. Runtime state is closed on revoke, remove, optional TTL expiry, or Bridge API shutdown.

## Scope

A shared session is bound to:

- source origin;
- exported cookie domains;
- profile;
- extension installation;
- configured Bridge API.

Subdomain inclusion is explicit. Browser navigation is checked against the session scope.

## Revocation

Revocation must be available from:

- the browser extension;
- the native Hermes plugin;
- the Bridge API admin surface.

Revoking a session means:

- mark the session as revoked;
- close the associated browser runtime context;
- delete stored session secrets from the vault;
- reject future actions for that session.

Removing a session also deletes the session row from the local vault.

## Alpha Caution

During alpha, avoid using the dangerous profile with:

- banking accounts;
- healthcare portals;
- government identity services;
- primary email accounts;
- password managers;
- payment accounts;
- critical admin panels;
- high-value social accounts.

Use non-destructive tests first, preferably on a test GitHub account.
