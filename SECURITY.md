# Security policy

## Supported versions
Only the [latest release](https://github.com/stiensnet-beep/loghi-studio/releases/latest) gets security fixes. The tab Check
in Loghi-studio says when there is a newer one.

## Reporting a problem
Please do not open a public issue for a security problem. Report it privately on GitHub:

1. Go to the tab [Security](https://github.com/stiensnet-beep/loghi-studio/security) of this repository.
2. Choose [Report a vulnerability](https://github.com/stiensnet-beep/loghi-studio/security/advisories/new).
3. Say which version you use, what somebody could do with the problem, and how to repeat it.

Only the maintainer can read the report. Loghi-studio is made by one person in spare time, so there is no fixed time for an
answer. You will hear what is done with the report, and you are named in the release notes if you like.

## What matters most
- **Server mode**, the part that can be reached from the internet: the login, the roles, and collections marked "for own use
  only". The login is home-made; read [SERVER-MODE.md](deploy/SERVER-MODE.md) before you put it online.
- **On your own computer**: Loghi-studio listens on 127.0.0.1 only and refuses requests from other websites. A way around that
  is a security problem.
- **The update button**: it only installs a ZIP file whose size and checksum are those that GitHub gives.

Problems in Loghi itself, in its Docker images or in Docker belong with their makers: [Loghi](https://github.com/knaw-huc/loghi).
