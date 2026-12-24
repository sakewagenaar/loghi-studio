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

Graphics card (experimental; tried by sakewagenaar on an RTX 5070 Laptop with 8 GB under Linux, not on Windows yet):
finding the lines and reading them can run on an NVIDIA card. The setting "gpu" is "off" (the default: no container is ever started with the card) or "auto" (use the card
when a Loghi container can reach it, which is tried first). A step that fails on the card is done
again with the processor, so a card that is too small or a driver that fails never costs a scan; a step that
failed on the card GPU_TRIES chunks in a row stays on the processor until the card is checked again.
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
GPU_OPTS = ["--gpus", "all"]        # all: with WSL 2 one card cannot be picked; Loghi then takes the first one
GPU_STEPS = ("lines", "htr")        # the steps that can run on a graphics card; the others are Java, processor only
GPU_KEEP = 600                      # seconds the answer about the graphics card is kept
GPU_TRIES = 2                       # chunks in a row a step may fail on the card before it stays on the processor
# TensorFlow takes the memory of the card in small steps; without this wide lines ran out of memory on a card of 8 GB
# (found and tried by sakewagenaar on an RTX 5070 Laptop, pull request 2 on GitHub)
GPU_MEMORY = "TF_FORCE_GPU_ALLOW_GROWTH=true TF_GPU_ALLOCATOR=cuda_malloc_async "
SMI = ["--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]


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


CHARSETS = ("tokenizer.json", "charlist.txt")     # Loghi looks in this order too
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


def page_text(xml):
    """The plain text of a PageXML file that somebody else may have made; None when there is nothing to take over:
    never read (only lines, no text), text outside the lines of a text region (a table), no PageXML, not to be opened.

    "" is a page on which Loghi looked for lines (laypa is the maker of the file) and has none. That is an empty page
    when the reading was finished, but a reading that broke off after the first step leaves such a file for every
    scan. A page without lines from another program says nothing: Transkribus makes a file for every scan."""
    try:
        root = ET.parse(xml).getroot()
        if not root.tag.endswith("}PcGts"):
            return None
        lines, read, text = page_lines(xml)
    except (OSError, ET.ParseError, LookupError, ValueError):       # LookupError: an encoding that Python does not know
        return None
    ns = root.tag.split("}")[0] + "}"
    if sum(1 for _ in root.iter(ns + "TextLine")) != lines or (lines and not read):
        return None
    if lines:
        return text
    if any((u.text or "").strip() for u in root.iter(ns + "Unicode")):
        return None
    return "" if (root.findtext(f"{ns}Metadata/{ns}Creator") or "").strip().lower() == "laypa" else None


def model_lacks(folder):
    """What keeps a folder from being a reading model: "config", "charlist", "keras", or None when it is one. The
    characters are in tokenizer.json; charlist.txt is the older form, which Loghi still reads and then converts."""
    p = Path(folder)
    if not (p / "config.json").exists():
        return "config"
    if not any((p / f).exists() for f in CHARSETS):
        return "charlist"
    return None if (p / "model.keras").exists() else "keras"     # older formats must be converted first


def model_chars(folder):
    """The characters a reading model knows, from the same file as Loghi takes them."""
    p = Path(folder) / CHARSETS[0]
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        chars = {t for t in data.values() if isinstance(t, str) and len(t) == 1} if isinstance(data, dict) else set()
        if not chars:
            raise ValueError("This tokenizer.json is not in the form of Loghi.")
        return chars
    return set((Path(folder) / CHARSETS[1]).read_text(encoding="utf-8"))


def model_mount(models_dir, name):
    """Docker options that put a model at /models/<name>. A model folder may be a link to a folder elsewhere; such a
    link leads nowhere inside a container, so then the folder it points to is handed over itself."""
    here = Path(models_dir) / name
    real = Path(os.path.realpath(here))
    if real == Path(os.path.realpath(models_dir)) / name:
        return ["-v", f"{Path(models_dir).as_posix()}:/models"]
    return ["-v", f"{real.as_posix()}:/models/{name}"]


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


def nvidia_cards(text):
    """The cards in the answer of nvidia-smi (SMI): [{"name", "mem" in bytes or None}]."""
    out = []
    for line in text.splitlines():
        name, comma, mem = line.rpartition(",")
        if comma and name.strip():
            mem = mem.strip()
            out.append({"name": name.strip(), "mem": int(mem) * 1048576 if mem.isdigit() else None})
    return out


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

    def host_cards(self):
        """The NVIDIA cards of this computer itself. None without the driver of NVIDIA, which brings nvidia-smi."""
        exe = None if sys.platform == "darwin" else shutil.which("nvidia-smi")
        if not exe:
            return []
        try:
            r = subprocess.run([exe, *SMI], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
                               creationflags=self.flags)
        except (OSError, subprocess.TimeoutExpired):
            return []
        return nvidia_cards(r.stdout) if r.returncode == 0 else []

    def gpu(self, probe=True):
        """Can a Loghi container use a graphics card? {"state", "cards", "why"}, with state
        - none: this computer has no NVIDIA card, or not its driver;
        - unknown: there is a card, but it was not tried (probe=False), Docker does not run or the Loghi image is
          not there yet;
        - refused: there is a card, but the container could not be started with it (why: "driver", too old for
          Loghi, or "docker", anything else);
        - ok: a container of the reading image saw the card. That image is the stricter one about the driver."""
        cards = self.host_cards()
        if not cards:
            return {"state": "none", "cards": [], "why": None}
        if not probe or self.image_size(IMG_HTR) is None:
            return {"state": "unknown", "cards": cards, "why": None}
        name = f"{PREFIX}gpu-check"
        try:
            r = subprocess.run([self.exe, "run", "--rm", "--pull", "never", "--name", name, *GPU_OPTS,
                                "--entrypoint", "nvidia-smi", IMG_HTR, *SMI], capture_output=True, text=True,
                               timeout=90, stdin=subprocess.DEVNULL, creationflags=self.flags)
        except (OSError, subprocess.TimeoutExpired):
            self.kill(name)
            return {"state": "refused", "cards": cards, "why": "docker"}
        seen = nvidia_cards(r.stdout) if r.returncode == 0 else []
        if seen:
            return {"state": "ok", "cards": seen, "why": None}
        old = "unsatisfied condition" in (r.stderr or "")
        return {"state": "refused", "cards": cards, "why": "driver" if old else "docker"}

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
        """The name of a running Loghi container that was not started by Loghi-studio, or None."""
        rc, out = self._call("ps", "--format", "{{.Names}}\t{{.Image}}")
        if rc:
            return None
        for line in out.splitlines():
            name, _, image = line.partition("\t")
            if image.startswith("loghi/docker.") and not name.startswith(PREFIX):
                return name
        return None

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


def pipeline(model, cpus, models_dir, gpu=()):
    """The Loghi steps for one work folder: (step number, container suffix, image, docker options, command).
    `gpu`: the suffixes of the steps that run on the graphics card (from GPU_STEPS)."""
    mod, line_mod = model_mount(models_dir, model), model_mount(models_dir, LINE_MODEL)
    htr = (
        "find /work/tmp/imagesnippets -type f -name '*.png' > /work/tmp/lines.txt\n"
        "echo $(wc -l < /work/tmp/lines.txt) lines\n"
        f"{GPU_MEMORY if 'htr' in gpu else ''}"
        "TF_USE_LEGACY_KERAS=0 LD_PRELOAD=/usr/lib/$(arch)-linux-gnu/libtcmalloc_minimal.so.4 "
        f"python3 /src/loghi-htr/src/main.py --model /models/{model} --batch_size 32 "
        "--inference_list /work/tmp/lines.txt --results_file /work/tmp/results.txt "
        f"--gpu {0 if 'htr' in gpu else -1} --output /work/tmp/output/ --beam_width 1")
    return [
        (1, "lines", IMG_LAYPA, MEM + line_mod + (GPU_OPTS if "lines" in gpu else []),
         ["python", "run.py", "-c", f"/models/{LINE_MODEL}/config.yaml", "-i", "/work", "-o", "/work", "--opts",
          "MODEL.WEIGHTS", "", "TEST.WEIGHTS", f"/models/{LINE_MODEL}/model_best_mIoU.pth", "MODEL.DEVICE",
          "cuda" if "lines" in gpu else "cpu"]),
        (2, "baselines", IMG_TOOL, [],
         [f"{BIN}/MinionExtractBaselines", "-input_path_image", "/work", "-input_path_png", "/work/page/",
          "-input_path_page", "/work/page/", "-output_path_page", "/work/page/",
          "-recalculate_textline_contours_from_baselines", "-as_single_region", NS]),
        (3, "cut", IMG_TOOL, [],
         [f"{BIN}/MinionCutFromImageBasedOnPageXMLNew", "-input_path", "/work", "-outputbase",
          "/work/tmp/imagesnippets/", "-tmpdir", "/work/tmp", "-output_type", "png", "-channels", "4",
          "-threads", str(cpus), NS]),
        (4, "htr", IMG_HTR, MEM + mod + (GPU_OPTS if "htr" in gpu else []), ["bash", "-c", htr]),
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
        self.gpu_lock = threading.Lock()
        self._gpu = (0.0, None)     # (when, what the engine said about the graphics card)
        self.gpu_failed = {}        # step -> chunks in a row it failed on the card and worked with the processor
        self._docker = (0.0, None)  # (when, what Docker said) for the queue page; asked at most every DOCKER_KEEP s
        default_models = srv.PROJECTS / "loghi" / "models"
        self.data = {"paused": False, "cpus": max(1, (os.cpu_count() or 4) * 5 // 8), "cpus_night": 0,
                     "chunk": 20, "models_dir": str(default_models) if default_models.is_dir() else "",
                     "min_free_gb": MIN_FREE_GB, "gpu": "off",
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
        """Reading models in the models folder: sub-folders with all that Loghi needs (see model_lacks)."""
        d = Path(self.data.get("models_dir") or "")
        out = []
        if d.is_dir():
            for e in sorted(os.scandir(d), key=lambda e: e.name):
                if e.is_dir() and re.fullmatch(self.srv.NAME_RE, e.name) and model_lacks(e.path) is None:
                    out.append(e.name)
        return out

    def default_model(self, models):
        """The reading model used when none is chosen: the last one chosen, else a REPUBLIC model, else the first."""
        last = self.data.get("last_model")
        return last if last in models else next((m for m in models if m.startswith("republic-recommended")),
                                                models[0] if models else None)

    def docker_problem(self):
        """What Docker said the last time, asked again when that is more than DOCKER_KEEP seconds ago."""
        at, said = self._docker
        if time.time() - at > DOCKER_KEEP:
            said = self.engine.available()
            self._docker = (time.time(), said)
        return said

    def gpu(self, fresh=False):
        """What is known about the graphics card, asked again after GPU_KEEP seconds. `fresh` (the button Check
        again) also gives a card that failed a new chance. Switched off: only which card there is, nothing runs on it."""
        with self.gpu_lock:
            at, facts = self._gpu
            if fresh or facts is None or facts["state"] == "unknown" or time.time() - at > GPU_KEEP:
                facts = self.engine.gpu(self.data["gpu"] == "auto") if hasattr(self.engine, "gpu") else {"state": "none", "cards": [], "why": None}
                self._gpu = (time.time(), facts)
                if fresh:
                    self.gpu_failed.clear()
        return dict(facts, mode=self.data["gpu"], failing=self._gpu_failing())

    def _gpu_failing(self):
        return [s for s in GPU_STEPS if self.gpu_failed.get(s, 0) >= GPU_TRIES]

    def gpu_steps(self, ask=True):
        """The steps that run on the graphics card now. ask=False: only from what is known already (the page)."""
        if self.data["gpu"] != "auto" or len(self._gpu_failing()) == len(GPU_STEPS):
            return ()
        facts = self.gpu() if ask else self._gpu[1]
        failing = self._gpu_failing()
        return tuple(s for s in GPU_STEPS if s not in failing) if facts and facts["state"] == "ok" else ()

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
                    "gpu_in_use": bool(self.gpu_steps(ask=False)),
                    "settings": {k: self.data[k] for k in ("cpus", "cpus_night", "chunk", "models_dir", "min_free_gb", "gpu")}}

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
    def add(self, cid, book, model=None, retry_skipped=False, enlarge=0, job=None):
        """`job` is the id of the job in the tab Add that puts its own book in the queue."""
        book_dir = self.srv.vol_path(cid, book)
        jobs = getattr(self.srv, "BOOKS", None)
        if jobs is not None and jobs.takes_text(cid, book, but=job):    # else its scans are read over the new text
            raise ValueError(f"Book {book} is already being added.")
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
        if "gpu" in data and data["gpu"] not in ("auto", "off"):
            raise ValueError("gpu must be auto or off.")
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
            if "gpu" in data and data["gpu"] != self.data["gpu"]:
                self.data["gpu"] = data["gpu"]
                self.gpu_failed.clear()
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
            def busy():
                other = self.engine.others()
                return other and ("Waiting: another Loghi run (not started by Loghi-studio) is active on this computer. "
                                  f"It is the container {other}. If you do not need it, stop it with: docker stop {other}")
            problem = self.engine.available()
            self._docker = (time.time(), problem)
            if not problem and (problem := busy()):
                self._clear = False
            elif not problem and not self._clear:
                self._set(it, step=None, message="Checking that no other Loghi run is active on this computer.")
                end = time.time() + self.settle
                while time.time() < end:
                    self.wake.wait(min(1, max(0.01, end - time.time())))
                    self._gate(it)
                problem = busy()
                self._clear = not problem
            if not problem:
                return
            self._set(it, step=None, message=problem)
            self.wake.wait(self.poll)
            self.wake.clear()

    def _step(self, it, step, work, log):
        """Run one Loghi step in its container. Returns the exit code; Stopped when the book was taken off the queue."""
        num, suffix, image, opts, cmd = step
        name = f"{PREFIX}{it['id']}-{suffix}"
        with self.lock:
            self.container = name
        rc = self.engine.run(name, image, opts, cmd, work, self.cpus_now(), log)
        with self.lock:
            self.container = None
        if it["id"] in self.cancelled:
            raise Stopped()
        return rc

    @staticmethod
    def _made(suffix, work, stems):
        """Did a step on the graphics card leave what the next steps need?"""
        if suffix == "lines":
            return all((work / "page" / f"{s}.xml").exists() for s in stems)
        results = work / "tmp" / "results.txt"
        return results.exists() and results.stat().st_size > 0

    @staticmethod
    def _undo(suffix, work):
        """Clear away what a step left half done, before it is run again with the processor."""
        if suffix == "lines":
            shutil.rmtree(work / "page", ignore_errors=True)
        else:
            (work / "tmp" / "results.txt").unlink(missing_ok=True)
            shutil.rmtree(work / "tmp" / "output", ignore_errors=True)
            (work / "tmp" / "output").mkdir(exist_ok=True)

    def _read(self, it, book, stems, files, log, label, gpu=True):
        """Run the Loghi steps on these scans, where possible on the graphics card (not with gpu=False).
        Returns (good stems, bad stems, the step that failed or None)."""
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
        on_card = self.gpu_steps() if gpu else ()
        plain = pipeline(it["model"], self.cpus_now(), self.data["models_dir"])
        for step, slow in zip(pipeline(it["model"], self.cpus_now(), self.data["models_dir"], on_card), plain):
            num, suffix = step[:2]
            if num == 4 and not any((work / "tmp" / "imagesnippets").rglob("*.png")):
                break               # no lines at all on these scans: nothing to read
            self._gate(it)
            self._set(it, step=num, message=f"Step {num} of 6, {STEPS[num]}: {label}.")
            rc = self._step(it, step, work, log)
            if suffix in on_card:
                if rc == 0 and self._made(suffix, work, stems):
                    self.gpu_failed.pop(suffix, None)
                elif self.engine.available():
                    rc = rc or 1        # Docker itself is gone: that says nothing about the card
                else:
                    self._gate(it)
                    self._set(it, message=f"The graphics card could not do step {num} of 6; it is done again with the processor.")
                    self._undo(suffix, work)
                    rc = self._step(it, slow, work, log)
                    if rc == 0:         # the processor could do it, so it was the card
                        self.gpu_failed[suffix] = self.gpu_failed.get(suffix, 0) + 1
                    gpu = False         # and when neither can, the scan that causes it is looked for without the card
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
            g1, b1, f1 = self._read(it, book, stems[:half], files, log, label, gpu)
            g2, b2, f2 = self._read(it, book, stems[half:], files, log, label, gpu)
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
                    good, bad, failed_step = self._read(it, book, chunk, files, log, label, gpu=bool(first))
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
                    on = "gpu" if self.gpu_steps(ask=False) else "cpu"
                    with self.lock:     # the speed of the processor says nothing about that of the card
                        old = self.data.get("rate") if self.data.get("rate_on", "cpu") == on else None
                        self.data["rate_on"] = on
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
