# Security Policy

Hermes Session Bridge handles browser session material. Treat every deployment as sensitive.

## Supported Versions

The project is currently in alpha. Security fixes target the latest `main` branch.

## Reporting a Vulnerability

Do not open a public issue containing secrets, cookies, tokens, private URLs, screenshots with sensitive data, or exploit details that would enable abuse.

Use GitHub private vulnerability reporting if it is enabled for this repository. If it is not available, open a minimal public issue that describes the affected component and ask for a private contact path. Do not include sensitive reproduction data in the public issue.

Useful non-sensitive information:

- affected version or commit;
- affected component;
- expected behavior;
- observed behavior;
- whether the issue requires local access, extension access, Bridge API access, or Hermes plugin access.

## Abuse Policy

Use this project only with accounts, systems, and sessions that you own or are explicitly authorized to access.

Do not use Hermes Session Bridge for phishing, credential theft, session hijacking, unauthorized access, bypassing access controls, or automating actions against systems without permission.

## Secret Handling

Do not commit real cookies, API tokens, admin tokens, extension tokens, browser session material, screenshots containing private data, SQLite vault files, or local `.env` files.

Before publishing changes, run a local search for private infrastructure details, credentials, and personal data.
