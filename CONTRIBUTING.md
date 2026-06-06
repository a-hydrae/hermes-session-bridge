# Contributing

Hermes Session Bridge is in alpha. Contributions should keep the public path focused on:

```text
Chromium extension -> self-hosted Bridge API -> native Hermes plugin -> Docker browser runtime
```

## Local Checks

Run:

```bash
make doctor
make check
make test
make build
make docker-build
```

Keep real external-site tests manual. CI should not require personal accounts or live third-party sites.

## Documentation

Public docs must not include maintainer-private infrastructure, local network addresses, local forwarding notes, or personal paths.
