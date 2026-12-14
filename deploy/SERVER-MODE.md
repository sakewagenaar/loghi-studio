# Loghi-studio in server mode

Server mode is for showing books to other people over the internet: looking, searching and checking lines
behind a login. Loghi itself does not run there, so the tabs Add, Queue, Collections and Check are switched off
and their requests are refused. The login is home-made (see `auth.py`); judge for yourself whether that is
enough for your use.

## What you need
- A machine with Docker and a reverse proxy that gives HTTPS (Caddy, nginx, Traefik).
- A host name of its own for the site. A path such as `example.org/loghi/` does not work.
- The books: per collection a folder with one folder per book (scans, `page/*.xml`, `txt/*.txt`).

## Step by step
1. Put this repository on the server and go to the folder `deploy/`.
2. Make three folders there: `data/`, `settings/` and `cache/`. The container runs as user 10001 and must be
   able to write the last two: `chown -R 10001:10001 settings cache`.
3. Copy the books to `data/<collection>/<book>/`. They are mounted read-only.
4. Make `settings/collections.json`. The roots are paths inside the container:

       {"collections": [
         {"id": "bildt", "title": "Het Bildt", "description": "", "years": "1591-1811",
          "root": "/data/bildt", "log": "/data/bildt/batch.log", "hits": []}
       ]}

5. In `compose.yml`, change `loghistudio.example.org` to your own host name (`LOGHI_HOSTS`; more names
   separated by commas). Requests for another host name are refused.
6. Make an account first; without one the server stops as soon as it starts. The image is built from the
   files in the folder above, and the password is printed once:

       docker compose build
       docker compose run --rm loghistudio python auth.py /settings <name> <admin|corrector|viewer>

   An account made later, while the server runs, works at once; no restart is needed.
7. Start it: `docker compose up -d`.
8. Let the reverse proxy pass `https://<your host name>` on to `127.0.0.1:8771`, with the `Host` header
   unchanged and the address of the visitor added to `X-Forwarded-For`.

## Settings (environment variables in `compose.yml`)
- `LOGHI_MODE=server`: server mode (set in the Dockerfile).
- `LOGHI_HOSTS`: the host name(s) of the site, separated by commas. Required.
- `LOGHI_SHOW_PRIVATE=1`: show the collections marked as scans for own use only after all. Only for a server
  where nobody but the owner has an account; remove it as soon as anyone else gets one.
- `LOGHI_INSECURE=1`: the session cookie without `Secure`, so a login also works over plain HTTP. Only for a
  test on your own machine; never behind the internet.
- `LOGHI_BASE`: the path of the session cookie (default `/`). The site itself must still be at the root of
  its host name.
- `LOGHI_STUDIO_SETTINGS`, `LOGHI_STUDIO_CACHE`: where the settings and the cache are (set in the Dockerfile:
  `/settings` and `/cache`).

## What your reverse proxy should do
- HTTPS only, with HSTS (`Strict-Transport-Security`), so a browser never sends the session cookie over HTTP.
- Limit the number of requests per address, if it can (Caddy with a rate-limit module, nginx `limit_req`).
  Loghi-studio limits wrong passwords itself (see below), but not the number of requests.
- Keep its own access log; the log of Loghi-studio only holds logins (see below).

## Good to know
- `compose.yml` opens port 8771 on this machine only. Never open it to the internet: Loghi-studio speaks
  plain HTTP there, and it believes the address in `X-Forwarded-For`, which only your proxy should set.
- Roles: an admin may change the lists of names and check lines; a corrector may check lines; a viewer may
  look and search.
- Wrong passwords: an address with five wrong attempts waits 15 minutes. A name with five wrong attempts,
  from whatever address, is slowed down to one attempt in five seconds, but it is never locked out.
  A session ends after 12 hours without use, or after 7 days. Sessions are kept in memory: a restart of the
  server (a new version, a reboot) logs everybody out.
- Accounts: the first admin is made with the command of step 6. After that an admin manages the accounts in
  the tab Accounts: a new account with a role, another role, a new password, removing. The server makes the
  password, shows it once and keeps only a hash; every change asks for the admin's own password again.
  There is no registration.
- Own password: a password made by the server is known to whoever passed it on. Until its owner chooses an
  own one in the tab My password (at least 12 characters), the page says so, and the tab Accounts shows it to
  the admin. Choosing one ends the other sessions of that account. Five wrong current passwords in a row end
  all sessions of the account.
- Log of logins: `settings/logins.log` gets one line per login (right or wrong, with the address), logout,
  request for a new password, change of an own password, and every change an admin makes to an account:
  time, what, name, address, separated by tabs. Passwords are never written. At 1 MB the file moves to
  `logins.log.1` (one older file is kept).
- The `Server` header says only `LoghiStudio`, without versions.
- Forgot the password: the login page has "Forgot your password?". No e-mail is sent; the admin sees in the
  tab Accounts who asked and gives a new password. The only admin who forgets the password uses the command
  of step 6 again, with the same name and the role admin.
- Look as: next to the name of who is logged in, an admin can choose to look as a corrector or a viewer,
  and go back. The server holds to the chosen role, so this shows what such an account can do.
- The tabs Add, Queue and Collections are shown to the admin with a note: they only work on the own
  computer, where Loghi runs.
- A collection marked as scans for own use only (the field `private` in `collections.json`) does not exist
  in server mode: it is not listed, not searched and its scans are not given. Better still: do not copy
  such scans to the server at all.
- Searching with a regular expression is switched off in server mode.
- Two correctors in the same book: "next line" gives a line to one of them and to nobody else for ten
  minutes. When somebody else saved a line after your page showed it, your save is refused with who saved
  what; pressing the button again saves your text in its place.
- Lines checked on the server are kept on the server, in `settings/corrections/<collection>/<book>.jsonl`.
  They do not go to the own computer by themselves. To use them there (for a training set), copy those files
  to the folder `settings/corrections/` of the own computer while Loghi-studio is stopped there. When the
  own computer has checked lines in the same book, add the lines of the server's file to the end of the own
  file instead of replacing it: every line is one check with its time, and the last one of a line counts.
- The lists of names of the name finder (`settings/names.json`) can be read by every account, with the
  relatives and references in them. Do not put people in them who may still be alive.
  `tools_gedcom_names.py` leaves those out by itself.
- `cache/` may be deleted; it is made again.

## Rights
Put only scans online that you may show.
