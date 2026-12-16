# Security Policy

## Reporting a Vulnerability

If you discover a security or integrity vulnerability in Resovo (for example, silent bypass of constitution freeze, forged human signoff handling, or command execution injection), please report it privately via GitHub Security Advisories on `roy-tong/Resovo` rather than opening a public issue.

## Scope & Trust Boundaries

- `resovo receipt run` executes local user-supplied commands inside the caller's environment; do not pass untrusted remote commands without sandboxing.
- `RESOVO_HOME` stores local research provenance; keep private manuscripts, credentials, and unpublished datasets out of public Git commits.
