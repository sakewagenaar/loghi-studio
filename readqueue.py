"""The reading queue: books waiting to be read by Loghi, one at a time.

A book is read in small chunks of scans (default 20). Each chunk gets its own work folder
(<book>/.loghi-studio-work) and goes through the six Loghi steps in Docker; the finished PageXML and
text are then moved into <book>/page and <book>/txt. So:
- after a stop, a crash or a reboot, only the chunk that was running is read again (resume per scan);
- a scan that fails is tried once more on its own, and skipped after the second failure;
- progress and the expected finishing time are known while a book is being read.

Pausing freezes the running container (docker pause); resuming continues exactly where it was.
Containers started here are named loghi-studio-<code of this copy>-*; other containers are never touched. While another
Loghi run is active on this computer, the queue waits.

State is kept in settings/queue.json. Scans are never changed: Loghi works on copies of them in the work folder
(not hard links, which would let a step that writes to an image change the scan itself). An existing page/<scan>.xml is only
replaced when that scan is read again (after a failure, or on request); the file it replaces is kept as
<scan>.xml.bak (one step back: reading again once more replaces that copy).

Reading again, enlarged: on a scan of a large page with small writing the line finder misses most lines.
A queue item with "enlarge": 2 reads all scans of the book again from a copy that is twice as large; the
coordinates in the PageXML are scaled back to the scan. The marker file lists the scans done this way
("enlarged") and, for every scan read here, the model that read it ("models"). Reading a book again, enlarged,
with another model reads the scans this model has not read that way yet (a scan without a known model counts as
read by another model).

Enlarging only helps scans that are small for their writing. On scans that are large already (5,400 to 5,900
pixels wide, FamilySearch) enlarging cut lines into pieces: on six scans of Menaldumadeel weesboek I 2 the same
model gave 130 snippets of a line when enlarged twice against 43 at scan size, with the same confidence, and the
line finder took four times as long (trial of 30 Nov 2026). So "enlarge": 1 reads a book again at the size of
its scans, and "enlarge": "auto" chooses 1 or 2 from the size of the scans (suggest_enlarge).
"""
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

LOGHI_VERSION = "2.3.2"
IMG_LAYPA = f"loghi/docker.laypa:{LOGHI_VERSION}"
IMG_HTR = f"loghi/docker.htr:{LOGHI_VERSION}"
IMG_TOOL = f"loghi/docker.loghi-tooling:{LOGHI_VERSION}"
BIN = "/src/loghi-tooling/minions/target/appassembler/bin"
NS = "-use_2013_namespace"
MEM = ["-m", "16g", "--shm-size", "8g"]


def _copy_code():
    """Four signs that differ per copy of Loghi-studio on this computer (per settings folder)."""
    where = os.environ.get("LOGHI_STUDIO_SETTINGS") or str(Path(__file__).resolve().parent)
    return hashlib.sha1(os.path.normcase(os.path.abspath(where)).encode("utf-8")).hexdigest()[:4]


PREFIX = f"loghi-studio-{_copy_code()}-"     # so a second copy never clears away the containers of this one
WORK_DIR = ".loghi-studio-work"
LOCAL_WORK = Path(os.environ.get("LOGHI_STUDIO_CACHE") or Path(__file__).resolve().parent / "cache") / "work"


def work_dir(book):
    """The work folder for a book: next to its scans, or on this computer when the book is on a network share
    (Docker cannot mount a network folder; since 25 Nov 2026 the scans are on the NAS)."""
    try:
        real = str(Path(book).resolve())
    except OSError:
        real = str(book)
    if real.startswith("\\\\") or real.startswith("//"):
        return LOCAL_WORK / hashlib.sha1(os.path.normcase(real).encode("utf-8")).hexdigest()[:12]
    return Path(book) / WORK_DIR


MARKER = ".loghi-studio.json"
LINE_MODEL = "baseline2"
OPEN_STATES = ("waiting", "running")
LAPTOP_PROGRESS = "laptop_chain_voortgang.txt"     # output of tools_laptop_chain.py, in the cache folder
NIGHT_HOURS = (23, 7)       # the night thread count applies from 23:00 to 07:00
LARGE_SCAN = 4000           # longest side in pixels from which a scan is read at its own size ("auto")
MIN_FREE_GB = 25            # disk space that must stay free when books are added (a setting in the tab Queue)
DOCKER_KEEP = 30            # seconds the answer of Docker is kept for the queue page
STEPS = {1: "finding the lines on the page", 2: "extracting the baselines", 3: "cutting out the lines",
         4: "reading the lines", 5: "merging text and reading order", 6: "writing the text files"}


class Stopped(Exception):
    pass


class DockerGone(Exception):
    """Docker stopped answering while a step was running; nothing is wrong with the scans."""


# ---------------------------------------------------------------- PageXML helpers

def page_lines(xml):
    """(lines found, lines that went through the reading step, plain text) of a PageXML file.

    The text has the same line order as the old page2txt.py. A line that was read has a TextEquiv
    element, even when Loghi read nothing in it; a page with lines but no TextEquiv at all was not read."""
    root = ET.parse(xml).getroot()
    ns = root.tag.split("}")[0] + "}"
    out, lines, read = [], 0, 0
    for region in root.iter(ns + "TextRegion"):
        for line in region.findall(ns + "TextLine"):
            lines += 1
            eqs = line.findall(ns + "TextEquiv")
            read += bool(eqs)
            u = eqs[-1].find(ns + "Unicode") if eqs else None
            if u is not None and u.text:
                out.append(u.text)
        out.append("")
    return lines, read, "\n".join(out).strip() + "\n"


def read_marker(book):
    try:
        data = json.loads((Path(book) / MARKER).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def replace_retry(src, dst, tries=20):
    """os.replace, but wait when another program (a search, the virus scanner) holds the target for a moment."""
    for attempt in range(tries):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(3)


def write_marker(book, data):
    p = Path(book) / MARKER
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_retry(tmp, p)


def shrink_page(xml, factor):
    """Scale the coordinates of a PageXML made from an enlarged copy back to the scan itself."""
    def pts(m):
        out = []
        for p in m.group(1).split():
            x, _, y = p.partition(",")
            out.append(f"{round(float(x) / factor)},{round(float(y) / factor)}")
        return 'points="' + " ".join(out) + '"'
    s = Path(xml).read_text(encoding="utf-8")
    s = re.sub(r'points="([^"]*)"', pts, s)
    s = re.sub(r'(imageWidth|imageHeight)="(\d+)"', lambda m: f'{m.group(1)}="{round(int(m.group(2)) / factor)}"', s)
    Path(xml).write_text(s, encoding="utf-8", newline=chr(10))


def enlarge_scan(src, dst, factor):
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        im.resize((im.width * factor, im.height * factor), Image.LANCZOS).save(dst, "JPEG", quality=92)


def suggest_enlarge(book, img_ext=(".jpg", ".jpeg"), sample=9):
    """The factor for reading a book again: 1 when its scans are large already, otherwise 2.

    Looks at the size of a few scans spread over the book (only the header of the file is read). Scans of 2,000
    to 3,000 pixels gained from enlarging twice; scans of 5,400 pixels and more lost by it (see the top of this file).
    """
    from PIL import Image
    files = sorted(e.path for e in os.scandir(book) if e.is_file() and e.name.lower().endswith(img_ext))
    if not files:
        return 2
    step = max(1, len(files) // sample)
    sides = []
    for f in files[::step][:sample]:
        try:
            with Image.open(f) as im:
                sides.append(max(im.size))
        except Exception:       # a scan that cannot be opened says nothing about the size of the others
            continue
    if not sides:
        return 2
    return 1 if sorted(sides)[len(sides) // 2] >= LARGE_SCAN else 2


def scan_state(book, img_ext=(".jpg", ".jpeg"), enlarge=0, model=None):
    """What still has to be read in a book folder.

    Returns {"scans": {stem: file name}, "todo": [stems], "failed_before": [stems], "skipped": [stems]}.
    - todo: no text file yet, or an empty text file while the lines on the page never reached the reading
      step (a failed read);
    - failed_before: the part of todo that failed in an earlier run;
    - skipped: failed twice in this program and given up (listed in the marker file).
    """
    book = Path(book)
    scans = {e.name.rsplit(".", 1)[0]: e.name for e in os.scandir(book)
             if e.is_file() and e.name.lower().endswith(img_ext)}
    sizes = {}
    tdir = book / "txt"
    if tdir.is_dir():
        sizes = {e.name[:-4]: e.stat().st_size for e in os.scandir(tdir) if e.name.endswith(".txt")}
    marker = read_marker(book)
    given_up = marker.get("failed", {})
    todo, failed_before, skipped = [], [], []
    if enlarge:     # read again, enlarged: everything that was not yet read this way (by this model)
        done, by = marker.get("enlarged", {}), marker.get("models", {})
        for stem in sorted(scans):
            again = done.get(stem) != enlarge or (model is not None and by.get(stem) != model)
            (skipped if stem in given_up else todo if again else []).append(stem)
        return {"scans": scans, "todo": todo, "failed_before": [], "skipped": skipped}
    for stem in sorted(scans):
        if stem in given_up:
            skipped.append(stem)
        elif stem not in sizes:
            todo.append(stem)
        elif sizes[stem] <= 2:
            xml = book / "page" / f"{stem}.xml"
            try:
                lines, read, _ = page_lines(xml) if xml.exists() else (0, 0, "")
            except ET.ParseError:
                lines, read = 1, 0
            if lines and not read:
                todo.append(stem)
                failed_before.append(stem)
    return {"scans": scans, "todo": todo, "failed_before": failed_before, "skipped": skipped}


def laptop_books(cache_dir, max_age=3600):
    """From the laptop chain's progress file: (book it is reading now or None, set of books it has started).

    Books are (collection, book) pairs. 'Now' only counts while the file changed in the last `max_age` seconds
    (the chain writes a line after every chunk of scans)."""
    f = Path(cache_dir) / LAPTOP_PROGRESS
    try:
        st = f.stat()
        with open(f, "rb") as fh:
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return None, set()
    now, seen = None, set()
    for line in text.splitlines():
        m = re.match(r"\d\d-\d\d \d\d:\d\d (start|done) ([^/\s]+)/(\S+)", line)
        if m:
            key = (m[2], m[3])
            if m[1] == "start":
                now = key
                seen.add(key)
            elif now == key:
                now = None
        elif line.startswith("ALLES KLAAR"):
            now = None
    if time.time() - st.st_mtime > max_age:
        now = None
    return now, seen


# ---------------------------------------------------------------- Docker

APPLE_SILICON = ("Reading books does not work on a Mac with an M processor (Apple silicon): the Loghi images are made "
                 "for Intel and AMD processors. Viewing, searching and correcting work.")


def apple_silicon():
    """True on a Mac with an M processor, where the Loghi images (linux/amd64 only) cannot run as they should."""
    return sys.platform == "darwin" and platform.machine() == "arm64"


def docker_user():
    """On Linux and macOS the Loghi containers run as the user who runs Loghi-studio (as Loghi's own scripts do),
    so the files they write in the work folder belong to that user and can be cleared away; root would own them
    otherwise. Windows has no such user number and does not need it."""
    return ["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []


class DockerEngine:
    """Thin layer over the docker command line; replaced by a fake in the tests."""

    def __init__(self):
        self.exe = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
        self.flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def _call(self, *args, timeout=60):
        try:
            r = subprocess.run([self.exe, *args], capture_output=True, text=True, timeout=timeout,
                               stdin=subprocess.DEVNULL, creationflags=self.flags)
            return r.returncode, r.stdout
        except (OSError, subprocess.TimeoutExpired):
            return 1, ""

    def available(self):
        """None when Docker answers, otherwise a sentence for the user: not installed, no permission, or not running
        (Docker Desktop on Windows and macOS, the docker service on Linux). On a Mac with an M processor reading
        does not work at all, and the queue says so."""
        if apple_silicon():
            return APPLE_SILICON
        if not (shutil.which("docker") or Path(self.exe).exists()):
            return "Docker is not installed on this computer. The tab Check says how to install it."
        try:
            r = subprocess.run([self.exe, "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True,
                               timeout=30, stdin=subprocess.DEVNULL, creationflags=self.flags)
        except (OSError, subprocess.TimeoutExpired):
            r = None
        if r is not None and r.returncode == 0:
            return None
        if r is not None and "permission denied" in (r.stderr or "").lower():
            return ("This user may not use Docker. Add the user to the group docker "
                    "(sudo usermod -aG docker $USER), log in again and restart Loghi-studio.")
        if sys.platform.startswith("linux"):
            return "Docker is not running. Start it with: sudo systemctl start docker. The queue continues by itself."
        return "Docker is not running. Start Docker Desktop; the queue continues by itself."

    def has_gpu(self):
        """True when an NVIDIA GPU is present on the host and Docker has the nvidia runtime."""
        if not shutil.which("nvidia-smi"):
            return False
        try:
            r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10,
                               stdin=subprocess.DEVNULL, creationflags=self.flags)
            if r.returncode != 0 or not r.stdout.strip():
                return False
        except (OSError, subprocess.TimeoutExpired):
            return False
        rc, out = self._call("info", "--format", "{{json .Runtimes}}", timeout=15)
        return rc == 0 and "nvidia" in out.lower()

    def info(self):
        """What the check of the installation needs to know of Docker: is it there, does it answer, and with how
        many processors and how much memory it may work."""
        found = bool(shutil.which("docker")) or Path(self.exe).exists()
        rc, out = self._call("info", "--format", "{{.ServerVersion}}|{{.Architecture}}|{{.NCPU}}|{{.MemTotal}}|{{.OSType}}",
                             timeout=30) if found else (1, "")
        parts = out.strip().split("|")
        if rc or len(parts) != 5 or not parts[0]:
            return {"found": found, "running": False, "said": self.available() if found else None}
        version, arch, cpus, mem, ostype = parts
        return {"found": True, "running": True, "version": version, "arch": arch, "os": ostype,
                "cpus": int(cpus) if cpus.isdigit() else None, "mem": int(mem) if mem.isdigit() else None}

    def image_size(self, image):
        """Bytes of an image on this computer; None when it is not there (or Docker does not answer)."""
        rc, out = self._call("image", "inspect", "--format", "{{.Size}}", image)
        return int(out.strip()) if rc == 0 and out.strip().isdigit() else None

    def pull(self, image, log, seen=None):
        """Download an image; every line Docker writes goes to the log and to `seen`. Gives the exit code."""
        with open(log, "ab") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} docker pull {image}\n".encode())
            f.flush()
            try:
                p = subprocess.Popen([self.exe, "pull", image], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, creationflags=self.flags)
            except OSError as e:
                f.write(f"could not start docker: {e}\n".encode())
                return 1
            with p:
                for raw in p.stdout:
                    f.write(raw)
                    f.flush()
                    if seen:
                        seen(raw.decode("utf-8", "replace").strip())
                return p.wait()

    def others(self):
        """True while a Loghi container that was not started by Loghi-studio is running."""
        rc, out = self._call("ps", "--format", "{{.Names}}\t{{.Image}}")
        if rc:
            return False
        for line in out.splitlines():
            name, _, image = line.partition("\t")
            if image.startswith("loghi/docker.") and not name.startswith(PREFIX):
                return True
        return False

    def run(self, name, image, opts, cmd, work, cpus, log):
        argv = [self.exe, "run", "--rm", "--name", name, f"--cpus={cpus}", *docker_user(), *opts,
                "-v", f"{Path(work).as_posix()}:/work", image, *cmd]
        with open(log, "ab") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} {name} ({cpus} threads)\n".encode())
            f.flush()
            try:
                return subprocess.call(argv, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       creationflags=self.flags)
            except OSError as e:
                f.write(f"could not start docker: {e}\n".encode())
                return 1

    def pause(self, name):
        self._call("pause", name)

    def unpause(self, name):
        self._call("unpause", name)

    def set_cpus(self, name, cpus):
        self._call("update", "--cpus", str(cpus), name)

    def kill(self, name):
        self._call("rm", "-f", name)

    def cleanup(self):
        """Remove containers left behind by an earlier run of this copy of the program (names start with PREFIX)."""
        rc, out = self._call("ps", "-a", "--filter", f"name=^{PREFIX}", "--format", "{{.Names}}")
        for name in out.split() if rc == 0 else []:
            if name.startswith(PREFIX):
                self.kill(name)


def pipeline(model, cpus, models_dir, gpu=False):
    """The Loghi steps for one work folder: (step number, container suffix, image, docker options, command)."""
    mod = ["-v", f"{Path(models_dir).as_posix()}:/models"]
    gpu_opts = MEM + (["--gpus", "all"] if gpu else []) + mod
    device = "cuda" if gpu else "cpu"
    htr_gpu = "0" if gpu else "-1"
    batch_size = 32
    htr = (
        "find /work/tmp/imagesnippets -type f -name '*.png' > /work/tmp/lines.txt\n"
        "echo $(wc -l < /work/tmp/lines.txt) lines\n"
        "TF_USE_LEGACY_KERAS=0 TF_FORCE_GPU_ALLOW_GROWTH=true TF_GPU_ALLOCATOR=cuda_malloc_async "
        "LD_PRELOAD=/usr/lib/$(arch)-linux-gnu/libtcmalloc_minimal.so.4 "
        f"python3 /src/loghi-htr/src/main.py --model /models/{model} --batch_size {batch_size} "
        "--inference_list /work/tmp/lines.txt --results_file /work/tmp/results.txt "
        f"--gpu {htr_gpu} --output /work/tmp/output/ --beam_width 1")
    return [
        (1, "lines", IMG_LAYPA, gpu_opts,
         ["python", "run.py", "-c", f"/models/{LINE_MODEL}/config.yaml", "-i", "/work", "-o", "/work", "--opts",
          "MODEL.WEIGHTS", "", "TEST.WEIGHTS", f"/models/{LINE_MODEL}/model_best_mIoU.pth", "MODEL.DEVICE", device]),
        (2, "baselines", IMG_TOOL, [],
         [f"{BIN}/MinionExtractBaselines", "-input_path_image", "/work", "-input_path_png", "/work/page/",
          "-input_path_page", "/work/page/", "-output_path_page", "/work/page/",
          "-recalculate_textline_contours_from_baselines", "-as_single_region", NS]),
        (3, "cut", IMG_TOOL, [],
         [f"{BIN}/MinionCutFromImageBasedOnPageXMLNew", "-input_path", "/work", "-outputbase",
          "/work/tmp/imagesnippets/", "-tmpdir", "/work/tmp", "-output_type", "png", "-channels", "4",
          "-threads", str(cpus), NS]),
        (4, "htr", IMG_HTR, gpu_opts, ["bash", "-c", htr]),
        (5, "merge", IMG_TOOL, mod,
         [f"{BIN}/MinionLoghiHTRMergePageXML", "-input_path", "/work/page", "-results_file",
          "/work/tmp/results.txt", "-config_file", f"/models/{model}/config.json",
          "-htr_code_config_file", "/work/tmp/output/config.json", NS]),
        (5, "order", IMG_TOOL, [],
         [f"{BIN}/MinionRecalculateReadingOrderNew", "-input_dir", "/work/page/", "-border_margin", "50",
          "-threads", str(cpus), NS]),
    ]


# ---------------------------------------------------------------- the queue

class Queue:
    def __init__(self, srv, settings_dir, cache_dir, engine=None):
        self.srv = srv
        self.file = Path(settings_dir) / "queue.json"
        self.cache_dir = Path(cache_dir)
        self.log_dir = Path(cache_dir) / "logs"
        self._synced = 0.0          # last time the open items were compared with their book folders
        self._sync_cache = {}
        self.engine = engine or DockerEngine()
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.thread = None
        self.container = None       # name of the running container, if any
        self.cancelled = set()
        self._state_cache = {}
        self.poll = 30              # seconds between checks while waiting for Docker or another run
        self.settle = 60            # another run must be absent this long (it has short gaps between its steps)
        self._clear = False         # True once no other Loghi run was seen for `settle` seconds
        self._docker = (0.0, None)
        self._gpu = None  # (when, what Docker said) for the queue page; asked at most every DOCKER_KEEP s
        default_models = srv.PROJECTS / "loghi" / "models"
        self.data = {"paused": False, "cpus": max(1, (os.cpu_count() or 4) * 5 // 8), "cpus_night": 0,
                     "chunk": 20, "models_dir": str(default_models) if default_models.is_dir() else "",
                     "min_free_gb": MIN_FREE_GB,
                     "rate": None, "items": []}
        if self.file.exists():
            try:
                self.data.update(json.loads(self.file.read_text(encoding="utf-8")))
            except ValueError:
                pass
        for it in self.data["items"]:
            if it["state"] == "running":    # interrupted by a restart: continues with the scans still unread
                it.update(state="waiting", step=None, message="Interrupted; continues with the scans that are still unread.")

    # ------------------------------------------------------------ bookkeeping
    def save(self):
        with self.lock:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.file)

    def models(self):
        """Reading models in the models folder: sub-folders with config.json, charlist.txt and model.keras (Loghi
        2.2.16 and newer only read model.keras; a model in the older format must be converted first)."""
        d = Path(self.data.get("models_dir") or "")
        out = []
        if d.is_dir():
            for e in sorted(os.scandir(d), key=lambda e: e.name):
                if e.is_dir() and re.fullmatch(self.srv.NAME_RE, e.name) and (Path(e.path) / "config.json").exists() \
                        and (Path(e.path) / "charlist.txt").exists() and (Path(e.path) / "model.keras").exists():
                    out.append(e.name)
        return out

    def default_model(self, models):
        """The reading model used when none is chosen: the last one chosen, else a REPUBLIC model, else the first."""
        last = self.data.get("last_model")
        return last if last in models else next((m for m in models if m.startswith("republic-recommended")),
                                                models[0] if models else None)

    def use_gpu(self):
        if self._gpu is None:
            self._gpu = bool(getattr(self.engine, "has_gpu", lambda: False)())
        return self._gpu

    def docker_problem(self):
        """What Docker said the last time, asked again when that is more than DOCKER_KEEP seconds ago."""
        at, said = self._docker
        if time.time() - at > DOCKER_KEEP:
            said = self.engine.available()
            self._docker = (time.time(), said)
        return said

    def line_model_ok(self):
        d = Path(self.data.get("models_dir") or "") / LINE_MODEL
        return (d / "config.yaml").exists() and (d / "model_best_mIoU.pth").exists()

    def cpus_now(self):
        night = self.data.get("cpus_night") or 0
        h = time.localtime().tm_hour
        if night and (h >= NIGHT_HOURS[0] or h < NIGHT_HOURS[1]):
            return night
        return self.data["cpus"]

    def _get(self, qid):
        for it in self.data["items"]:
            if it["id"] == qid:
                return it
        raise KeyError("unknown queue item")

    def is_open(self, cid, book):
        with self.lock:
            return next((it["state"] for it in self.data["items"]
                         if it["collection"] == cid and it["book"] == book and it["state"] in OPEN_STATES), None)

    def sync_outside(self, force=False):
        """Bring the items that are not running in line with their book folders.

        Scans can be read outside this queue (by the laptop chain, or by another item of the same book). A waiting
        item whose book has nothing left becomes 'done'; one that is partly read shows how far it is, and says so
        while the laptop is reading it. A failed or stopped item whose book was read completely later also
        becomes 'done'. Runs at most once a minute unless forced."""
        if not force and time.time() - self._synced < 60:
            return False
        self._synced = time.time()
        lap_now, lap_seen = laptop_books(self.cache_dir)
        with self.lock:
            items = [it for it in self.data["items"] if it["state"] in ("waiting", "failed", "stopped")]
        changed = False
        for it in items:
            cid, name = it["collection"], it["book"]
            try:
                book = Path(self.srv.vol_path(cid, name))
            except Exception:
                continue
            enlarge = it.get("enlarge") or 0
            key = (enlarge, it.get("model")) + tuple(self._mtime(p) for p in (book, book / "txt", book / "page",
                                                                               book / MARKER))
            hit = self._sync_cache.get(it["id"])
            if hit and hit[0] == key:
                st = hit[1]
            else:
                try:
                    st = scan_state(book, enlarge=enlarge, model=it.get("model"))
                except OSError:
                    continue
                self._sync_cache[it["id"]] = (key, st)
            left = len(st["todo"])
            on_laptop = lap_now == (cid, name)
            by = "on the laptop" if (cid, name) in lap_seen else "outside this queue"
            with self.lock:
                if it["state"] not in ("waiting", "failed", "stopped"):
                    continue
                total = max(it.get("total") or 0, left)
                if left == 0 and not on_laptop:
                    if st["skipped"] and it["state"] != "waiting":
                        continue
                    if not st["skipped"]:
                        (book / "txt").mkdir(exist_ok=True)
                        (book / "txt" / ".done").touch()
                    read = total - len(st["skipped"])
                    msg = f"Done {by}: {read} scan{'s' if read != 1 else ''} read."
                    if st["skipped"]:
                        msg += f" {len(st['skipped'])} skipped earlier (failed twice)."
                    it.update(state="done", total=total, done=total, step=None, message=msg,
                              finished=self._mtime(book / "txt") or time.time())
                    changed = True
                elif it["state"] == "waiting":
                    done = total - left
                    if on_laptop:
                        msg = f"Being read on the laptop: {done} of {total} scans read."
                    elif done:
                        msg = f"Partly read {by}: {done} of {total} scans read; the rest is read here."
                    else:
                        msg = it.get("message")
                    if (done, msg) != (it.get("done"), it.get("message")):
                        it.update(total=total, done=done, message=msg)
                        changed = True
        if changed:
            self.save()
        return changed

    def public(self):
        self.sync_outside()
        with self.lock:
            rate = self.data.get("rate")
            t = time.time()
            items = []
            for it in self.data["items"]:
                d = dict(it)
                left = max(0, (it.get("total") or 0) - (it.get("done") or 0))
                d["left"] = left
                d["eta"] = None
                if it["state"] in OPEN_STATES and rate and not self.data["paused"]:
                    t += left * rate
                    d["eta"] = t
                items.append(d)
            models = self.models()
            problems = []
            if not self.data.get("models_dir") or not Path(self.data["models_dir"]).is_dir():
                problems.append("The folder with the Loghi models is not set or does not exist. Set it under Settings below.")
            elif not self.line_model_ok():
                problems.append(f"The line model ({LINE_MODEL}) is missing in the models folder. The tab Check says where to get it.")
            elif not models:
                problems.append("There is no reading model in the models folder. The tab Check says why each folder there was skipped.")
            default = self.default_model(models)
        docker = self.docker_problem()      # outside the lock: Docker may take a while to answer
        if docker:
            problems.append(docker)
        with self.lock:
            problem = " ".join(problems) or None
            return {"paused": self.data["paused"], "items": items, "models": models, "problem": problem,
                    "default_model": default,
                    "rate": rate, "cpus_now": self.cpus_now(), "cpu_count": os.cpu_count() or 1,
                    "settings": {k: self.data[k] for k in ("cpus", "cpus_night", "chunk", "models_dir", "min_free_gb")}}

    def books(self, cid):
        """Per book of a collection: what is still to be read (for the form 'add to the queue')."""
        root = self.srv.COLL.root(cid)
        out = []
        for v in self.srv.list_volumes(cid):
            if not v["scans"]:
                continue
            book = root / v["name"]
            key = tuple(self._mtime(p) for p in (book, book / "txt", book / "page", book / MARKER))
            hit = self._state_cache.get(str(book))
            if hit and hit[0] == key:
                st = hit[1]
            else:
                st = scan_state(book)
                self._state_cache[str(book)] = (key, st)
            out.append({"name": v["name"], "scans": v["scans"], "todo": len(st["todo"]),
                        "failed_before": len(st["failed_before"]), "skipped": len(st["skipped"]),
                        "queued": self.is_open(cid, v["name"]),
                        "other_run": bool(v["running"]) and not self.is_open(cid, v["name"])})
        return out

    @staticmethod
    def _mtime(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return None

    # ------------------------------------------------------------ changes from the interface
    def add(self, cid, book, model=None, retry_skipped=False, enlarge=0):
        book_dir = self.srv.vol_path(cid, book)
        models = self.models()
        model = model or self.default_model(models)
        if model not in models:
            raise ValueError("This reading model is not in the models folder.")
        if self.is_open(cid, book):
            raise ValueError(f"Book {book} is already in the queue.")
        if retry_skipped:
            marker = read_marker(book_dir)
            if marker.pop("failed", None):
                write_marker(book_dir, marker)
        if enlarge not in (0, 1, 2, 3, "auto"):
            raise ValueError("enlarge must be 0, 1, 2, 3 or auto.")
        if enlarge not in (0, 1) and importlib.util.find_spec("PIL") is None:
            raise ValueError("Reading a book again enlarged needs Pillow. Install it with: pip install pillow")
        if enlarge == "auto":
            enlarge = suggest_enlarge(book_dir)
        st = scan_state(book_dir, enlarge=enlarge, model=model)
        if not st["todo"]:
            raise ValueError(f"Book {book} has no unread scans.")
        item = {"id": uuid.uuid4().hex[:10], "collection": cid, "book": book, "model": model, "state": "waiting",
                "enlarge": enlarge,
                "total": len(st["todo"]), "done": 0, "failed": [], "step": None, "added": time.time(),
                "started": None, "finished": None,
                "message": f"Waiting. {len(st['todo'])} scan{'s' if len(st['todo']) != 1 else ''} to read"
                           + (" again, enlarged" if enlarge > 1 else " again, at the size of the scan" if enlarge else "")
                           + (f", of which {len(st['failed_before'])} failed in an earlier run." if st["failed_before"] else ".")}
        with self.lock:
            self.data["items"].append(item)
            self.data["last_model"] = model
            self.save()
        self.srv._vol_cache.pop(cid, None)
        self.wake.set()
        return dict(item)

    def change(self, qid, data):
        with self.lock:
            it = self._get(qid)
            items = self.data["items"]
            if "model" in data:
                if it["state"] != "waiting":
                    raise ValueError("Only a waiting book can get another reading model.")
                if data["model"] not in self.models():
                    raise ValueError("This reading model is not in the models folder.")
                it["model"] = data["model"]
            if "move" in data:
                if it["state"] != "waiting":
                    raise ValueError("Only a waiting book can be moved.")
                waiting = [x for x in items if x["state"] == "waiting"]
                i = waiting.index(it)
                j = {"up": i - 1, "down": i + 1, "top": 0, "bottom": len(waiting) - 1}.get(data["move"])
                if j is None:
                    raise ValueError("Unknown move.")
                j = max(0, min(len(waiting) - 1, j))
                waiting.insert(j, waiting.pop(i))
                rest = iter(waiting)
                self.data["items"] = [next(rest) if x["state"] == "waiting" else x for x in items]
            self.save()
            return dict(it)

    def remove(self, qid):
        """Stop a running book, or take a waiting or finished book off the list. Read scans are kept."""
        with self.lock:
            it = self._get(qid)
            if it["state"] == "running":
                self.cancelled.add(qid)
                name = self.container
                it["message"] = "Stopping."
            else:
                self.data["items"].remove(it)
                name = None
            self.save()
        if name:
            self.engine.kill(name)
        self.srv._vol_cache.pop(it["collection"], None)
        self.wake.set()
        return dict(it)

    def clear_finished(self):
        with self.lock:
            n = len(self.data["items"])
            self.data["items"] = [it for it in self.data["items"] if it["state"] in OPEN_STATES]
            self.save()
            return {"removed": n - len(self.data["items"])}

    def set_settings(self, data):
        with self.lock:
            ncpu = os.cpu_count() or 1
            for key, lo, hi in (("cpus", 1, ncpu), ("cpus_night", 0, ncpu), ("chunk", 1, 200), ("min_free_gb", 1, 10000)):
                if key in data:
                    try:
                        val = int(data[key])
                    except (TypeError, ValueError):
                        raise ValueError(f"{key} must be a whole number.")
                    if not lo <= val <= hi:
                        raise ValueError(f"{key} must be between {lo} and {hi}.")
                    self.data[key] = val
            if "models_dir" in data:         # empty: not set yet (the other settings can be saved all the same)
                d = str(data["models_dir"] or "").strip()
                if d and not Path(d).is_dir():
                    raise ValueError(f"This folder does not exist: {d}")
                self.data["models_dir"] = str(Path(d)) if d else ""
            name = self.container
            if "paused" in data:
                self.data["paused"] = bool(data["paused"])
            self.save()
            paused, cpus = self.data["paused"], self.cpus_now()
        if name:
            if "paused" in data:
                (self.engine.pause if paused else self.engine.unpause)(name)
            if "cpus" in data or "cpus_night" in data:
                self.engine.set_cpus(name, cpus)
        self.wake.set()
        return self.public()

    # ------------------------------------------------------------ running
    def _set(self, it, **kw):
        with self.lock:
            it.update(kw)

    def _gate(self, it):
        """Block while paused; leave with Stopped when this book was taken off the queue."""
        while True:
            if it["id"] in self.cancelled:
                raise Stopped()
            if not self.data["paused"]:
                return
            self._set(it, message="Paused. Choose Resume to continue.")
            self.wake.wait(self.poll)
            self.wake.clear()

    def _ready(self, it):
        """Wait until Docker runs and no other Loghi run is active."""
        while True:
            self._gate(it)
            busy = "Waiting: another Loghi run (not started by Loghi-studio) is active on this computer."
            problem = self.engine.available()
            self._docker = (time.time(), problem)
            if not problem and self.engine.others():
                problem, self._clear = busy, False
            elif not problem and not self._clear:
                self._set(it, step=None, message="Checking that no other Loghi run is active on this computer.")
                end = time.time() + self.settle
                while time.time() < end:
                    self.wake.wait(min(1, max(0.01, end - time.time())))
                    self._gate(it)
                if self.engine.others():
                    problem = busy
                else:
                    self._clear = True
            if not problem:
                return
            self._set(it, step=None, message=problem)
            self.wake.wait(self.poll)
            self.wake.clear()

    def _read(self, it, book, stems, files, log, label):
        """Run the Loghi steps on these scans. Returns (good stems, bad stems)."""
        work = work_dir(book)
        shutil.rmtree(work, ignore_errors=True)
        (work / "tmp" / "imagesnippets").mkdir(parents=True)
        (work / "tmp" / "output").mkdir()
        factor = it.get("enlarge") or 0
        for stem in stems:
            src, dst = book / files[stem], work / files[stem]
            if factor > 1:
                enlarge_scan(src, dst, factor)
            else:
                shutil.copyfile(src, dst)
        failed_step = None
        for num, suffix, image, opts, cmd in pipeline(it["model"], self.cpus_now(), self.data["models_dir"], gpu=self.use_gpu()):
            if num == 4 and not any((work / "tmp" / "imagesnippets").rglob("*.png")):
                break               # no lines at all on these scans: nothing to read
            self._gate(it)
            self._set(it, step=num, message=f"Step {num} of 6, {STEPS[num]}: {label}.")
            name = f"{PREFIX}{it['id']}-{suffix}"
            with self.lock:
                self.container = name
            rc = self.engine.run(name, image, opts, cmd, work, self.cpus_now(), log)
            with self.lock:
                self.container = None
            if it["id"] in self.cancelled:
                raise Stopped()
            if rc != 0:
                failed_step = num
                break
        good, bad = [], []
        if failed_step is None:
            self._set(it, step=6, message=f"Step 6 of 6, {STEPS[6]}: {label}.")
            (book / "page").mkdir(exist_ok=True)
            (book / "txt").mkdir(exist_ok=True)
            for stem in stems:
                xml = work / "page" / f"{stem}.xml"
                try:
                    if factor > 1:
                        shrink_page(xml, factor)
                    lines, read, text = page_lines(xml)
                except (OSError, ET.ParseError):
                    bad.append(stem)
                    continue
                if lines and not read:
                    bad.append(stem)    # lines were found but they never reached the reading step
                    continue
                dest = book / "page" / f"{stem}.xml"
                if dest.exists():
                    replace_retry(dest, dest.with_suffix(".xml.bak"))
                shutil.move(str(xml), str(dest))
                tmp = book / "txt" / f"{stem}.txt.part"
                tmp.write_text(text, encoding="utf-8")
                replace_retry(tmp, book / "txt" / f"{stem}.txt")
                good.append(stem)
            if good:
                marker = read_marker(book)
                if factor:
                    marker.setdefault("enlarged", {}).update({s: factor for s in good})
                marker.setdefault("models", {}).update({s: it["model"] for s in good})
                write_marker(book, marker)
        shutil.rmtree(work, ignore_errors=True)
        if failed_step is not None:
            if self.engine.available():
                raise DockerGone()
            if len(stems) == 1:
                return [], list(stems), failed_step
            half = len(stems) // 2      # a step failed: find the scan that causes it by halving
            g1, b1, f1 = self._read(it, book, stems[:half], files, log, label)
            g2, b2, f2 = self._read(it, book, stems[half:], files, log, label)
            return g1 + g2, b1 + b2, (f1 or f2 or failed_step) if not (g1 or g2) else None
        return good, bad, None

    def _run_item(self, it):
        cid, book_name = it["collection"], it["book"]
        self.log_dir.mkdir(parents=True, exist_ok=True)
        log = self.log_dir / f"{cid}_{book_name}_{it['id']}.log"
        self._set(it, state="running", started=it.get("started") or time.time(), finished=None)
        self.save()
        final, message = "done", ""
        try:
            book = self.srv.vol_path(cid, book_name)
            st = scan_state(book, enlarge=it.get("enlarge") or 0, model=it["model"])
            files, todo = st["scans"], st["todo"]
            total = max(it.get("total") or 0, (it.get("done") or 0) + len(todo))
            self._set(it, total=total, done=total - len(todo))
            tries, given_up, streak = {}, [], 0
            while todo:
                self._ready(it)
                first = [s for s in todo if not tries.get(s)]
                chunk = (first or todo)[:self.data["chunk"]]
                n0 = it["done"] + 1
                label = (f"scans {n0} to {n0 + len(chunk) - 1} of {total}" if first
                         else f"second try for {len(chunk)} scan{'s' if len(chunk) != 1 else ''}")
                t0 = time.time()
                try:
                    good, bad, failed_step = self._read(it, book, chunk, files, log, label)
                except DockerGone:
                    continue            # _ready waits until Docker is back; the chunk is read again
                streak = streak + 1 if failed_step and not good else 0
                if streak >= 2:
                    raise RuntimeError(f"Loghi step {failed_step} ({STEPS[failed_step]}) keeps failing; no scan was "
                                       f"marked as skipped. The output of Loghi is in {log}")
                for s in bad:
                    tries[s] = tries.get(s, 0) + 1
                    if tries[s] >= 2:
                        given_up.append(s)
                todo = [s for s in todo if s not in good and tries.get(s, 0) < 2]
                if good:
                    per = (time.time() - t0) / len(chunk)
                    with self.lock:
                        old = self.data.get("rate")
                        self.data["rate"] = per if not old else 0.7 * old + 0.3 * per
                with self.lock:
                    it["done"] = total - len(todo)
                    it["failed"] = sorted(given_up)
                    self.save()
                self.srv._vol_cache.pop(cid, None)
            if given_up:
                marker = read_marker(book)
                marker.setdefault("failed", {}).update({s: time.strftime("%Y-%m-%d") for s in given_up})
                write_marker(book, marker)
            st = scan_state(book, enlarge=it.get("enlarge") or 0, model=it["model"])
            if not st["todo"] and not st["skipped"]:
                (book / "txt").mkdir(exist_ok=True)
                (book / "txt" / ".done").touch()
            read = total - len(given_up)
            message = f"Done: {read} scan{'s' if read != 1 else ''} read."
            if given_up:
                message += (f" {len(given_up)} failed twice and {'were' if len(given_up) != 1 else 'was'} skipped: "
                            f"{', '.join(sorted(given_up)[:20])}.")
        except Stopped:
            final, message = "stopped", "Stopped at your request. The scans that were read are kept."
        except Exception as e:  # keep the queue alive
            final, message = "failed", f"Failed: {str(e).strip(chr(39) + chr(34))}"
        try:
            shutil.rmtree(work_dir(self.srv.COLL.root(cid) / book_name), ignore_errors=True)
        except Exception:
            pass
        self.cancelled.discard(it["id"])
        self._set(it, state=final, step=None, message=message, finished=time.time())
        self.save()
        self.srv._vol_cache.pop(cid, None)
        if self.srv.NAMES is not None:
            self.srv.NAMES.trigger()    # search the new text for the names on the list

    def run_pending(self):
        while True:
            try:
                self.sync_outside(force=True)
            except Exception:
                pass
            lap_now = laptop_books(self.cache_dir)[0]     # the book the laptop reads now is left to the laptop
            with self.lock:
                if self.data["paused"]:
                    return
                it = next((x for x in self.data["items"] if x["state"] == "waiting"
                           and (x["collection"], x["book"]) != lap_now), None)
            if it is None:
                return
            self._run_item(it)

    def _loop(self):
        self.engine.cleanup()
        while True:
            self.wake.wait(60)
            self.wake.clear()
            try:
                self.run_pending()
            except Exception:
                time.sleep(5)

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()
        self.wake.set()
