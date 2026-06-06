# v0.1.0-alpha Release Notes

Hermes Session Bridge alpha lets a user share an authenticated browser session with a self-hosted Hermes agent through:

```text
Chromium extension -> self-hosted Bridge API -> native Hermes plugin -> Docker browser runtime
```

## Compatibility

- Chromium-based browsers with Developer mode enabled.
- Linux host with Docker and Docker Compose for the Bridge API/browser runtime.
- Hermes with the native `hermes-session-bridge` plugin enabled.

## Install Summary

1. Clone the public repository.
2. Run `./scripts/install.sh`.
3. Enable the native Hermes plugin.
4. Ask Hermes to run `browser_bridge_setup_wizard`.
5. Load the unpacked extension from `apps/extension/dist`.
6. Run `browser_bridge_status`.
7. Use a test GitHub account for the first non-destructive smoke test.

## Security Warning

The alpha profile is dangerous. It lets software running on infrastructure controlled by the user use browser session material from a browser where the user is already logged in. Do not run the Bridge API on infrastructure you do not control.

Hermes tool output must not contain raw cookies or tokens. The model may still see page URLs, visible text, sanitized element metadata, screenshot references, and errors returned by tools.

## Known Limitations

- Some sites may not work.
- Some apps may require manual login.
- Some sites may block automation.
- Granular approvals for submit, payments, deletions, and irreversible changes are not implemented yet.
- Alpha APIs and install steps may change.
