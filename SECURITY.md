# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| Latest stable release (currently the 1.8.x line) | Yes |
| Current pre-release line, when one is published | Yes, best effort |
| Older releases | No — please update to the latest release first |

Security fixes are shipped in a new release rather than backported to older
versions. Reports are handled on a best-effort basis via GitHub's private
vulnerability reporting (below); there is no guaranteed response time.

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

## Stored account password

The integration stores the X-Sense account email and password in the Home
Assistant config entry. The X-Sense cloud login is password-based (Cognito
SRP) and the session refresh token is not durable enough to restore a
session on its own after a restart, so the password is needed to sign back
in automatically. Protect it accordingly:

- Anyone who can read the Home Assistant configuration (including backups
  that contain `.storage/core.config_entries`) can recover the reusable
  X-Sense account password, not just a revocable token.
- The security of the stored password is therefore the security of the Home
  Assistant instance and its backups. Restrict admin and file access, and
  protect backups of the configuration.
- Changing the password in the X-Sense app invalidates the stored copy; the
  integration will ask you to sign in again.

Accounts that require an additional Cognito challenge at sign-in (MFA such
as SMS or authenticator codes, or a forced password change) are not
supported: sign-in stops with a specific "additional sign-in challenge"
error instead of a generic failure.
