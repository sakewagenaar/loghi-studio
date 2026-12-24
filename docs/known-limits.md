# Known limits

## Where it was tried
- Windows 11 with Python 3.14 and Docker Desktop: made and used there.
- Linux: by the maker in a container only (server mode, and reading three scans as a user without root rights). A user tried
  an earlier version on Ubuntu 24.04 with Python 3.12 ([issue 1](https://github.com/stiensnet-beep/loghi-studio/issues/1)).
- macOS: only the automatic tests have run there. They are listed apart on GitHub, because GitHub often has no Mac free for them.
- The automatic tests run on Windows, Linux and macOS with Python 3.10 and 3.14.

## Reading books
- The queue expects the Loghi images of version 2.3.2, and scans as JPG.
- Reading does not work on a Mac with an M processor.
- Reading on an NVIDIA graphics card is experimental, and off by default. It was tried on one card, under Linux; not on
  Windows yet ([more](reading-books.md#reading-on-a-graphics-card-experimental)).
- Several copies on one computer leave each other's Docker containers alone (each names them after its own settings folder),
  but they do not share the processor and the memory wisely. Let one copy read at a time.

## Correcting
- The tab Correct is new and has seen little use. That checked lines make a better reading model is the aim, not yet a
  result: see [FINDINGS.md](FINDINGS.md).

## Interface
- The Frisian texts were not checked by someone who writes Frisian.
- No full round with a screen reader by an outside tester has been done yet. The login page has no button for high contrast.

## Server mode
- One user at a time on the own computer; server mode has three roles (admin, corrector, viewer). The admin makes the
  accounts; there is no registration.
- The login is home-made. Judge for yourself before you put it on the internet.
- A forgotten password is asked from the admin on the login page; no e-mail is sent.
- It must be at the root of a host name of its own; a path such as `example.org/loghi/` does not work.

## Code
- Parts of the code come from the first use and mean little elsewhere: the reading of a `batch.log`, the hits of older search
  scripts (`hits*.md`), and the research scripts `tools_*` and `runpod_jobs/`.
