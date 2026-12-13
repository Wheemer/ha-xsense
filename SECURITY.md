# Security Policy

## Reporting a vulnerability

Please do not report security vulnerabilities in a public issue. Use GitHub's
private vulnerability reporting form instead:

https://github.com/Wheemer/ha-xsense/security/advisories/new

Include the affected version, reproduction steps, impact, and any relevant
logs or proof of concept. We will acknowledge the report, investigate it, and
coordinate a fix before public disclosure.

For non-security bugs and feature requests, open a regular GitHub issue.

## Minimum-version compatibility tests

The supported minimum is Home Assistant 2026.12.2, tested on Python 3.14.
The minimum-version job uses Home Assistant's own dependency requirements.
The tests run as the runner user in a separate network namespace with only
loopback enabled. This allows local test servers without exposing test
dependencies to traffic from outside that namespace.

X-Sense does not package or pin `aiohttp` at runtime. Home Assistant manages
the installed `aiohttp` version; users should keep Home Assistant up to date
for security fixes.
