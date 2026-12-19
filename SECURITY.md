# Security policy

## Supported versions

Only the latest release gets security fixes. To stay current, update ACWD Water Usage in the Marketplace, or in HACS before Home Assistant 2026.11.

## Reporting a vulnerability

Report it privately through GitHub: <https://github.com/funkadelic/ha-acwd/security/advisories/new>. Please don't open a public issue for a suspected vulnerability.

Include your ACWD Water Usage and Home Assistant versions, the steps to reproduce it, and what happened. Remove your ACWD login, verification codes, account details and meter number from any logs or captures first.

One person maintains this integration in their spare time, so there is no guaranteed response or fix time.

## Known limits

These come from how the integration signs in, so they don't need a report:

- **Your ACWD login is stored in Home Assistant.** The integration signs in to the portal as you, so it saves your username, password and session cookies in Home Assistant's own storage, which is not encrypted. Anyone who can read your Home Assistant configuration folder or an unencrypted backup can read them.
- **The ACWD portal is outside this project.** Report a problem with the portal itself to [ACWD](https://www.acwd.org/).

Do report a password, verification code or session cookie that shows up in logs or error messages, or a way to make the integration send your login anywhere other than the ACWD portal.
