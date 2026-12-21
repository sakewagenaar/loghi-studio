"""The check of the installation: what Loghi-studio needs on this computer, what is there and what is missing.

GET /api/health gives the facts; the page (tab Check) turns them into lines, each with a word for its state and
a sentence on how to put it right. Only on the own computer: in server mode Loghi does not run.
Docker is asked through the engine of the reading queue (a fake one in the tests).
POST /api/health/pull downloads the Loghi images that are missing, one after another, in the background.
"""
import ctypes
import importlib
import importlib.metadata
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import readqueue
import update

IMAGES = (readqueue.IMG_LAYPA, readqueue.IMG_HTR, readqueue.IMG_TOOL)
IMAGES_SIZE = 15e9          # bytes the three images take together (8.85 + 4.87 + 1.24 GB for 2.3.2)
KEEP = 30                   # seconds a check is kept; "Check again" asks a fresh one
LAYER = re.compile(r"^([0-9a-f]{6,}): (Pulling fs layer|Already exists|Pull complete)")


def memory_total():
    """Bytes of memory of this computer, or None."""
    if sys.platform == "win32":
        class Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + \
                       [(n, ctypes.c_ulonglong) for n in ("total", "avail", "page", "page_avail", "virt", "virt_avail", "ext")]
        s = Status()
        s.dwLength = ctypes.sizeof(s)
        return int(s.total) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else None
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return None


def _writable(d):
    try:
        Path(d).mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=d, prefix=".check-"):
            pass
        return True
    except OSError:
        return False


def _inside(child, parent):
    try:
        Path(child).resolve().relative_to(Path(parent).resolve())
        return True
    except (ValueError, OSError):
        return False


def _docker_place():
    """A folder on the disk where Docker keeps its images, as far as can be known."""
    if sys.platform == "win32":
        d = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Docker"
        return d if d.is_dir() else Path(os.environ.get("SystemDrive", "C:") + "\\")
    return Path("/var/lib/docker") if Path("/var/lib/docker").is_dir() else Path("/")


class Health:
    def __init__(self, srv, queue):
        self.srv = srv
        self.queue = queue
        self.lock = threading.Lock()
        self._kept = (0.0, None)
        self.pulling = {"running": False, "image": None, "layers": 0, "done": 0, "pulled": [], "error": None,
                        "finished": None}
        self.installing = False

    # ------------------------------------------------------------ Pillow
    def install_pillow(self):
        """Install Pillow with pip for the Python that runs Loghi-studio (it enlarges small scans before reading),
        or bring it up to date when it is there. Gives {"version"}; a ValueError says in one sentence why it did
        not work and what to do instead."""
        with self.lock:
            if self.installing:
                raise ValueError("Pillow is being installed already.")
            self.installing = True
        try:
            try:
                r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--upgrade", "pillow"],
                                   capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired):
                r = None
            said = ((r.stdout or "") + (r.stderr or "")) if r is not None else ""
            if r is None or r.returncode:
                if "externally-managed" in said:
                    raise ValueError("This Python does not let pip install anything. Install Pillow with the package "
                                     "manager of the computer, for example: sudo apt install python3-pil")
                if "No module named pip" in said:
                    raise ValueError("pip is not installed with this Python. Install pip, or install Pillow with the "
                                     "package manager of the computer, for example: sudo apt install python3-pil")
                if re.search(r"WinError 5|Access is denied|Permission denied|Toegang geweigerd", said):
                    raise ValueError("Pillow could not be replaced, probably because Loghi-studio has it in use. Stop "
                                     "Loghi-studio, give this command in a command window and start Loghi-studio "
                                     "again: python -m pip install --upgrade pillow")
                raise ValueError("Installing Pillow did not work. Try it yourself in a command window: "
                                 "python -m pip install pillow")
            importlib.invalidate_caches()
            self._kept = (0.0, None)
            try:
                return {"version": importlib.metadata.version("pillow")}
            except importlib.metadata.PackageNotFoundError:
                return {"version": None}
        finally:
            with self.lock:
                self.installing = False

    # ------------------------------------------------------------ the facts
    def check(self, fresh=False):
        with self.lock:
            at, facts = self._kept
            if fresh or facts is None or time.time() - at > KEEP:
                facts = self._facts()
                self._kept = (time.time(), facts)
            return dict(facts, pull=dict(self.pulling))

    def _facts(self):
        srv, q = self.srv, self.queue
        engine = q.engine
        try:
            pillow = importlib.metadata.version("pillow")
        except importlib.metadata.PackageNotFoundError:
            pillow = None
        cols = srv.COLL.public()
        info = dict(engine.info()) if hasattr(engine, "info") else {"found": True, "running": engine.available() is None}
        info["gpu"] = q.use_gpu() if info.get("running") else False
        images = [{"name": i, "size": engine.image_size(i) if info.get("running") and hasattr(engine, "image_size") else None}
                  for i in IMAGES]
        places = [("settings", srv.SETTINGS_DIR), ("cache", srv.CACHE_DIR)] + \
                 [("collection:" + c["title"], c["root"]) for c in cols if c["exists"]] + [("docker", _docker_place())]
        disks = {}
        for label, path in places:
            try:
                key = os.stat(path).st_dev
                use = shutil.disk_usage(path)
            except OSError:
                continue
            d = disks.setdefault(key, {"path": str(path), "free": use.free, "total": use.total, "for": []})
            d["for"].append(label)
        return {
            "system": {"os": sys.platform, "machine": platform.machine(), "python": sys.version.split()[0], "python_ok": sys.version_info >= (3, 10),
                       "python_end": update.python_end(), "pillow": pillow},
            "settings": {"dir": str(srv.SETTINGS_DIR), "writable": _writable(srv.SETTINGS_DIR),
                         "inside_program": _inside(srv.SETTINGS_DIR, srv.HERE)},
            "collections": dict(self._collections(cols), count=len(cols), missing=[c["title"] for c in cols if not c["exists"]]),
            "docker": info,
            "images": images,
            "models": self._models(),
            "disks": list(disks.values()),
            "memory": memory_total(),
            "need": {"docker_memory": 16e9, "free": (q.data.get("min_free_gb") or readqueue.MIN_FREE_GB) * 1e9,
                     "images": IMAGES_SIZE, "version": readqueue.LOGHI_VERSION},
        }

    def _collections(self, cols):
        """Collections without books whose folder holds scans itself, and scans whose name cannot be shown."""
        loose, bad = [], []
        for c in cols:
            if not c["exists"]:
                continue
            try:
                vols = self.srv.list_volumes(c["id"])
            except (KeyError, OSError):
                continue
            if not vols:
                try:
                    with os.scandir(c["root"]) as it:
                        n = sum(1 for e in it if e.is_file() and e.name.lower().endswith(self.srv.IMG_EXT))
                except OSError:
                    n = 0
                if n:
                    loose.append({"title": c["title"], "scans": n})
            names = [v for v in vols if v.get("bad_names")]
            if names:
                bad.append({"title": c["title"], "scans": sum(v["bad_names"] for v in names),
                            "books": [v["name"] for v in names]})
        return {"loose_scans": loose, "bad_names": bad}

    def _models(self):
        q = self.queue
        d = q.data.get("models_dir") or ""
        out = {"dir": d, "exists": bool(d) and Path(d).is_dir(), "line": readqueue.LINE_MODEL, "line_found": False,
               "line_missing": [], "reading": [], "skipped": [], "default": None}
        if not out["exists"]:
            return out
        line = Path(d) / readqueue.LINE_MODEL
        out["line_found"] = line.is_dir()
        out["line_missing"] = [f for f in ("config.yaml", "model_best_mIoU.pth") if not (line / f).exists()]
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name.lower())
        except OSError:
            entries = []
        for e in entries:
            if not e.is_dir() or e.name == readqueue.LINE_MODEL or e.name.startswith("."):
                continue
            p = Path(e.path)
            why = None if re.fullmatch(self.srv.NAME_RE, e.name) else "name"
            why = why or (None if (p / "config.json").exists() else "config")
            why = why or (None if (p / "charlist.txt").exists() else "charlist")
            why = why or (None if (p / "model.keras").exists() else "keras")
            (out["skipped"].append({"name": e.name, "why": why}) if why else out["reading"].append(e.name))
        out["default"] = q.default_model(q.models())
        return out

    # ------------------------------------------------------------ downloading the images
    def pull(self):
        """Start downloading the images that are missing. Gives the state of the download."""
        engine = self.queue.engine
        with self.lock:
            if self.pulling["running"]:
                return dict(self.pulling)
            if not hasattr(engine, "pull"):
                raise ValueError("Downloading the images is not possible here.")
            said = engine.available()
            if said is not None:
                raise ValueError(said)
            missing = [i for i in IMAGES if engine.image_size(i) is None]
            if not missing:
                raise ValueError("The Loghi images are on this computer already.")
            try:
                free = shutil.disk_usage(_docker_place()).free
            except OSError:
                free = None
            if free is not None and free < IMAGES_SIZE + 5e9:
                raise ValueError("There is not enough free space on the disk for the Loghi images (about 15 GB).")
            self.pulling = {"running": True, "image": None, "layers": 0, "done": 0, "pulled": [], "error": None,
                            "finished": None}
            self._kept = (0.0, None)
        threading.Thread(target=self._pull, args=(missing,), daemon=True).start()
        return dict(self.pulling)

    def _pull(self, images):
        log = Path(self.queue.log_dir) / "images.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        engine, error = self.queue.engine, None
        for image in images:
            layers, done = set(), set()

            def seen(line, layers=layers, done=done):
                m = LAYER.match(line)
                if m:
                    layers.add(m.group(1))
                    if m.group(2) != "Pulling fs layer":
                        done.add(m.group(1))
                    with self.lock:
                        self.pulling.update(layers=len(layers), done=len(done))
            with self.lock:
                self.pulling.update(image=image, layers=0, done=0)
            try:
                rc = engine.pull(image, log, seen)
            except Exception as e:      # the download runs on its own: whatever happens, the page must hear of it
                with open(log, "a", encoding="utf-8") as f:
                    f.write(f"could not download {image}: {type(e).__name__}: {e}\n")
                rc = 1
            if rc:
                error = image
                break
            with self.lock:
                self.pulling["pulled"].append(image)
        with self.lock:
            self.pulling.update(running=False, image=None, error=error, finished=time.time())
            self._kept = (0.0, None)
