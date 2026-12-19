"""A new version of Loghi-studio: looking whether there is one, and putting it in place.

Looking (GET /api/update?look=1) asks GitHub for the latest release of the public repository, at most once a
day (fresh=1: now), and the Python package index for the newest Pillow when Pillow is installed. Only the usual
request goes out (the address of the computer, the name Loghi-studio and its version); nothing about collections
or books. What was found is kept in cache/update/latest.json. Without look or fresh nothing is asked.

Putting in place (POST /api/update; only on the own computer, never in server mode):
1. the ZIP file of the release is downloaded to cache/update/ and checked: its size and checksum (SHA-256) as
   GitHub gives them, every name inside it, and the version in its server.py;
2. it is unpacked beside the program first. Then every file is put in place, after the file it replaces was
   copied to cache/update/backup-<old version>-<time>/. The folders settings/, cache/ and training/ are never
   written to. When this stops half-way, everything is put back;
3. a helper is started and the server stops. The helper is the update.py of the old version, run from the backup,
   so it still works when the new version does not. It starts the new version with launch.py; when that does not
   answer with the new version number, it puts the old files back and starts the old version again. What happened
   is in cache/update/result.json and cache/update/update.log.

Not for a working copy made with git (use git pull) and not in a container (build the image again).
LOGHI_STUDIO_UPDATE_FROM names another address than GitHub for the release (for a trial, or a mirror of your own).

This file must be able to run on its own: only the standard library, no other module of Loghi-studio.
"""
import datetime
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

REPO = "stiensnet-beep/loghi-studio"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
PYPI = "https://pypi.org/pypi/pillow/json"
KEEP = 24 * 3600            # seconds an answer of GitHub is kept
AGAIN = 600                 # seconds before asking again after asking did not work
MAX_ZIP = 200_000_000       # bytes; the program is about 3 MB
MAX_UNPACKED = 500_000_000
MAX_FILES = 2000
BACKUPS = 2                 # earlier backups that are kept
NEVER = ("settings", "cache", "training")       # top folders that an update never writes to
NEEDED = ("server.py", "index.html", "launch.py", "update.py")
MANIFEST = "update-manifest.json"
RUNNING = ("downloading", "checking", "placing", "restarting")
# the month in which a Python series gets its last security fix (python.org, "Status of Python versions")
PYTHON_END = {(3, 10): "2026-10", (3, 11): "2027-10", (3, 12): "2028-10", (3, 13): "2029-10", (3, 14): "2030-10"}

BAD_ZIP = "The file of the new version is not a ZIP file of Loghi-studio. Nothing was changed."
BLOCKED = {
    "server": "In server mode a new version is put in place by whoever runs the server.",
    "git": "This copy of Loghi-studio is a working copy made with git. Update it with git pull.",
    "container": "Loghi-studio runs in a container here. Build the image again from the new version.",
    "readonly": "The program folder of Loghi-studio cannot be written to.",
}


def version_key(v):
    """'v1.2.0' -> (1, 2, 0, 1). A trial version ('0.8.0-beta') comes before the version itself. None: not a version."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?(-[\w.]+)?", (v or "").strip())
    return (int(m[1]), int(m[2]), int(m[3] or 0), 0 if m[4] else 1) if m else None


def newer(a, b):
    """Is version a newer than version b?"""
    ka, kb = version_key(a), version_key(b)
    return bool(ka and kb and ka > kb)


def numbers(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


def python_fits(needs, have=None):
    """Does this Python meet what a package asks ('>=3.11')? Only the lowest version it names is looked at."""
    have = tuple(have or sys.version_info[:2])
    return all(have >= (int(a), int(b)) for a, b in re.findall(r">=\s*(\d+)\.(\d+)", needs or ""))


def python_end(series=None, today=None):
    """'2026-10' when this series of Python gets no security fixes any more, else None."""
    end = PYTHON_END.get(tuple(series or sys.version_info[:2]))
    if end is None:             # older than 3.10 (said elsewhere) or newer than this list
        return None
    today = today or datetime.date.today()
    return end if (today.year, today.month) > tuple(int(x) for x in end.split("-")) else None


def fetch(url, version="", limit=2_000_000, timeout=20):
    """The bytes of a small answer."""
    req = urllib.request.Request(url, headers={"User-Agent": f"Loghi-studio/{version or '?'}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too much data")
    return data


def download(url, target, progress=None, version="", limit=MAX_ZIP, timeout=60):
    """A file, written beside its target first; progress(bytes so far)."""
    target = Path(target)
    part = target.with_name(target.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": f"Loghi-studio/{version or '?'}"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "wb") as f:
        n = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            n += len(chunk)
            if n > limit:
                raise ValueError("The file of the new version is larger than expected. Nothing was changed.")
            f.write(chunk)
            if progress:
                progress(n)
    os.replace(part, target)


# ---------------------------------------------------------------- the ZIP file and the files of the program
def safe(name):
    """Is this a plain path inside the program folder, outside the folders an update never writes to?"""
    if not isinstance(name, str) or not name or "\\" in name or ":" in name or name.startswith("/"):
        return False
    parts = PurePosixPath(name).parts
    return bool(parts) and all(p not in ("", ".", "..") and p.strip() == p for p in parts) and parts[0].lower() not in NEVER


def members(z):
    """(ZipInfo, path inside the program folder) for every file in the ZIP. The one folder that holds everything
    (loghi-studio-1.2.0/) is left out of the paths. A ValueError when a name could write outside the program."""
    infos = [i for i in z.infolist() if not i.is_dir()]
    if not infos or len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise ValueError(BAD_ZIP)
    first = {i.filename.split("/", 1)[0] for i in infos}
    prefix = first.pop() + "/" if len(first) == 1 and all("/" in i.filename for i in infos) else ""
    out, seen = [], set()
    for i in infos:
        name = i.filename[len(prefix):]
        link = (i.external_attr >> 16) & 0o170000 == 0o120000
        if not safe(name) or link or name.lower() in seen:
            raise ValueError(BAD_ZIP)
        seen.add(name.lower())
        out.append((i, name))
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip(path, version, size=None, digest=None):
    """A ValueError when this is not the whole, unchanged ZIP file of that version of Loghi-studio."""
    path = Path(path)
    if size and path.stat().st_size != size:
        raise ValueError("The file of the new version did not arrive whole. Try again.")
    if digest:
        kind, _, want = digest.partition(":")
        if kind != "sha256" or sha256(path) != want.strip().lower():
            raise ValueError("The file of the new version is not the file that GitHub names: its checksum differs. Nothing was changed.")
    try:
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None:
                raise ValueError(BAD_ZIP)
            found = {name: info for info, name in members(z)}
            if any(n not in found for n in NEEDED):
                raise ValueError(BAD_ZIP)
            m = re.search(r'^VERSION = "([^"]+)"', z.read(found["server.py"]).decode("utf-8", "replace"), re.M)
    except (zipfile.BadZipFile, OSError):
        raise ValueError(BAD_ZIP) from None
    if not m or m.group(1) != version:
        raise ValueError("The file of the new version holds another version than the release says. Nothing was changed.")


def put(src, dst):
    """Copy src over dst; dst is whole at every moment. A file that is in use for a moment gets a few more tries."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".new")
    try:
        shutil.copyfile(src, tmp)
        shutil.copymode(src, tmp)
        for attempt in range(10):
            try:
                os.replace(tmp, dst)
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.5)
    finally:
        tmp.unlink(missing_ok=True)


def rollback(here, backup, manifest=None):
    """Put the files of the earlier version back: what was replaced or removed comes from the backup, what was added goes."""
    here, backup = Path(here), Path(backup)
    if manifest is None:
        manifest = json.loads((backup / MANIFEST).read_text(encoding="utf-8"))
    for name in list(manifest.get("replaced", [])) + list(manifest.get("removed", [])):
        if safe(name) and (backup / name).is_file():
            put(backup / name, here / name)
    for name in manifest.get("added", []):
        if safe(name):
            (here / name).unlink(missing_ok=True)


def install(zip_path, here, backup, old, new, staging, known=None):
    """Unpack the ZIP beside the program, then put every file in place; a file that is replaced goes to the backup
    first. known: the files of the version that is there now, when they are known; those that the new version no
    longer has are moved to the backup. When putting in place stops half-way, everything is put back and the
    error goes on. Gives the manifest, which is also written into the backup."""
    here, backup, staging = Path(here), Path(backup), Path(staging)
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        files = members(z)
        for info, name in files:
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if os.name == "posix" and (info.external_attr >> 16) & 0o111:      # start_loghi_studio.sh stays a program
                os.chmod(target, 0o755)
    names = [name for _, name in files]
    have = set(names)
    gone = [n for n in (known or []) if n not in have and safe(n) and (here / n).is_file()]
    manifest = {"from": old, "to": new, "time": time.time(), "replaced": [], "added": [], "removed": [], "files": names}
    backup.mkdir(parents=True, exist_ok=True)
    try:
        for name in names:
            target = here / name
            if target.exists():
                (backup / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup / name)
                manifest["replaced"].append(name)
            else:
                manifest["added"].append(name)
            put(staging / name, target)
        for name in gone:
            (backup / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(here / name, backup / name)
            manifest["removed"].append(name)
            (here / name).unlink()
    except Exception:
        rollback(here, backup, manifest)
        raise
    (backup / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(staging, ignore_errors=True)
    return manifest


# ---------------------------------------------------------------- inside the server
class Updater:
    def __init__(self, srv, fetch=fetch, download=download):
        self.srv = srv
        self.here = Path(srv.HERE)
        self.dir = Path(srv.CACHE_DIR) / "update"
        self.fetch, self.download = fetch, download
        self.source = os.environ.get("LOGHI_STUDIO_UPDATE_FROM") or LATEST
        # the ZIP file must come from the releases of the repository (or from the same place as an own address)
        self.downloads = DOWNLOADS if self.source == LATEST else self.source.rsplit("/", 1)[0] + "/"
        self.lock = threading.Lock()
        self.asking = threading.Lock()
        self.job = {"state": None, "version": None, "done": 0, "total": 0, "error": None}
        self.restart = None         # set by the server: restart(backup) starts the helper and stops the server
        self._writable = (0.0, None, True)      # when it was tried, for which folder, how it went

    def blocked(self):
        """Why a new version cannot be put in place here (a key of BLOCKED), or None."""
        if os.environ.get("LOGHI_MODE") == "server":
            return "server"
        if (self.here / ".git").exists():
            return "git"
        if Path("/.dockerenv").exists():
            return "container"
        at, where, ok = self._writable
        if where != self.here or time.time() - at > 300:        # tried with a file: asking the system is not reliable
            try:
                with tempfile.NamedTemporaryFile(dir=self.here, prefix=".check-"):
                    ok = True
            except OSError:
                ok = False
            self._writable = (time.time(), self.here, ok)
        return None if ok else "readonly"

    def kept(self):
        try:
            data = json.loads((self.dir / "latest.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def pillow(self):
        try:
            return importlib.metadata.version("pillow")
        except importlib.metadata.PackageNotFoundError:
            return None

    def look(self, fresh=False):
        """What GitHub says about the latest release; asked at most once a day, or now when fresh."""
        with self.asking:
            info, now = self.kept(), time.time()
            if not fresh and (now - info.get("asked", 0) < KEEP or now - info.get("tried", 0) < AGAIN):
                return info
            info["tried"] = now
            try:
                rel = json.loads(self.fetch(self.source, self.srv.VERSION).decode("utf-8"))
                tag = rel["tag_name"]
                if version_key(tag) is None:
                    raise ValueError(tag)
                asset = next((a for a in rel.get("assets") or [] if str(a.get("name", "")).endswith(".zip")
                              and a.get("state", "uploaded") == "uploaded"), None)
                info.update(asked=now, error=None, latest=tag.lstrip("v"), published=rel.get("published_at"),
                            notes=str(rel.get("body") or "")[:20000], url=rel.get("html_url"),
                            zip={"url": asset["browser_download_url"], "size": asset.get("size"), "digest": asset.get("digest")}
                            if asset else None)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                info["error"] = "GitHub could not be asked for the newest version. Is there a connection to the internet?"
            if self.pillow():
                try:        # the answer names every file of every release: a few MB
                    about = json.loads(self.fetch(PYPI, self.srv.VERSION, limit=40_000_000).decode("utf-8"))["info"]
                    # a Pillow that asks a newer Python than this one is not offered: pip would not install it
                    info["pillow"] = about["version"] if python_fits(about.get("requires_python")) else None
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                tmp = self.dir / "latest.tmp"
                tmp.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
                os.replace(tmp, self.dir / "latest.json")
            except OSError:
                pass
            return info

    def result(self):
        """How the last update went (written by the helper), for a week."""
        try:
            r = json.loads((self.dir / "result.json").read_text(encoding="utf-8"))
            return r if time.time() - r.get("time", 0) < 7 * 86400 else None
        except (OSError, ValueError, AttributeError):
            return None

    def status(self, look=False, fresh=False):
        why = self.blocked()
        info = self.look(fresh) if (look or fresh) and why != "server" else self.kept()
        current, latest, have = self.srv.VERSION, info.get("latest"), self.pillow()
        is_newer = newer(latest, current)
        with self.lock:
            job = dict(self.job)
        return {"current": current, "latest": latest, "newer": is_newer, "published": info.get("published"),
                "notes": info.get("notes") if is_newer else None, "url": info.get("url"), "asked": info.get("asked"),
                "error": info.get("error"), "blocked": why, "can": is_newer and bool(info.get("zip")) and not why,
                "job": job, "result": self.result(), "program": str(self.here),
                "pillow": {"have": have, "latest": info.get("pillow"),
                           "newer": bool(have and info.get("pillow")) and numbers(info["pillow"]) > numbers(have)}}

    def start(self, busy=None):
        """Begin putting the newest version in place. busy: a sentence on why not now (Loghi is reading), or None."""
        why = self.blocked()
        if why:
            raise ValueError(BLOCKED[why])
        info = self.kept()
        if not newer(info.get("latest"), self.srv.VERSION) or not info.get("zip"):
            raise ValueError("There is no newer version to put in place.")
        if busy:
            raise ValueError(busy)
        with self.lock:
            if self.job["state"] in RUNNING:
                raise ValueError("The update is running already.")
            self.job = {"state": "downloading", "version": info["latest"], "done": 0, "total": info["zip"].get("size") or 0,
                        "error": None}
        threading.Thread(target=self._run, args=(info,), daemon=True).start()
        with self.lock:
            return dict(self.job)

    def _set(self, **kw):
        with self.lock:
            self.job.update(kw)

    def log(self, text):
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / "update.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except OSError:
            pass

    def known_files(self):
        """The files of the version that runs now, when an earlier update wrote them down."""
        for d in sorted(self.dir.glob("backup-*"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                m = json.loads((d / MANIFEST).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if m.get("to") == self.srv.VERSION:
                return m.get("files")
        return None

    def _run(self, info):
        old, new = self.srv.VERSION, info["latest"]
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            url = info["zip"]["url"]
            if not str(url).startswith(self.downloads):
                raise ValueError("The file of the new version is not at the place of the releases. Nothing was changed.")
            self.log(f"update from {old} to {new}: downloading {url}")
            target = self.dir / f"loghi-studio-{new}.zip"
            self.download(url, target, lambda n: self._set(done=n), self.srv.VERSION)
            self._set(state="checking")
            check_zip(target, new, info["zip"].get("size"), info["zip"].get("digest"))
            self._set(state="placing")
            known = self.known_files()
            backups = sorted(self.dir.glob("backup-*"), key=lambda p: p.stat().st_mtime, reverse=True)
            for d in backups[BACKUPS:]:             # our own earlier backups; the newest ones stay
                shutil.rmtree(d, ignore_errors=True)
            backup = self.dir / f"backup-{old}-{time.strftime('%Y%m%d-%H%M%S')}"
            m = install(target, self.here, backup, old, new, self.dir / "new", known)
            self.log(f"files in place: {len(m['replaced'])} replaced, {len(m['added'])} added, {len(m['removed'])} removed; "
                     f"the earlier files are in {backup}")
            target.unlink(missing_ok=True)
            self._set(state="restarting")
            if self.restart:
                self.restart(backup)
        except ValueError as e:
            self.log(f"stopped: {e}")
            self._set(state="failed", error=str(e))
        except Exception as e:       # runs on its own: whatever happens, the page must hear of it
            self.log(f"stopped: {type(e).__name__}: {e}")
            self._set(state="failed", error="The update did not work; nothing was changed. What went wrong is in the "
                                            "file update.log in the folder cache/update.")


# ---------------------------------------------------------------- the helper, after the server stopped
def port_in_use(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def running_version(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=5) as r:
            return json.loads(r.read().decode("utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None


def launch(here, port, log, *what):
    """python launch.py <what> <port> of the copy in here; what it says goes to the log."""
    with open(log, "a", encoding="utf-8") as f:
        try:
            return subprocess.run([sys.executable, str(Path(here) / "launch.py"), what[0], str(port), *what[1:]],
                                  cwd=str(here), stdin=subprocess.DEVNULL, stdout=f, stderr=f, timeout=240,
                                  env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
        except (OSError, subprocess.SubprocessError) as e:
            f.write(f"launch.py {what[0]}: {type(e).__name__}: {e}\n")
            return 1


def finish(here, port, backup, wait=60, start=None, stop=None, version=None, in_use=None):
    """The server stopped and the files of the new version are in place: start it. When it does not answer with
    the new version, put the earlier files back and start the earlier version. Gives the result, also written to
    result.json beside the backup."""
    here, backup = Path(here), Path(backup)
    home = backup.parent
    log = home / "update.log"
    start = start or (lambda: launch(here, port, log, "start", "--no-browser"))
    stop = stop or (lambda: launch(here, port, log, "stop", "--force"))
    version = version or (lambda: running_version(port))
    in_use = in_use or (lambda: port_in_use(port))

    def say(text):
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")

    def free():
        end = time.time() + wait
        while in_use() and time.time() < end:
            time.sleep(0.5)
        return not in_use()

    manifest = json.loads((backup / MANIFEST).read_text(encoding="utf-8"))
    old, new = manifest["from"], manifest["to"]
    result = {"from": old, "to": new, "ok": False, "error": None, "runs": None, "backup": str(backup)}
    if not free():                  # the server did not stop: it still runs the earlier version from memory
        say("the server did not stop; the earlier files are put back")
        rollback(here, backup, manifest)
        result.update(error="stop", runs=version())
    else:
        say(f"starting version {new}")
        start()
        if version() == new:
            say(f"version {new} runs")
            result.update(ok=True, runs=new)
        else:
            say(f"version {new} did not start; the earlier files are put back")
            stop()
            free()
            rollback(here, backup, manifest)
            say(f"starting version {old} again")
            start()
            result.update(error="start", runs=version())
            say(f"runs now: {result['runs']}")
    result["time"] = time.time()
    tmp = home / "result.tmp"
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, home / "result.json")
    return result


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "finish":
        finish(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    else:
        print(__doc__)
        sys.exit(2)
