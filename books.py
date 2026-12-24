"""Adding books (volumes) to a collection, as background jobs.

Three kinds of job:
- "folder":  copy the scans (*.jpg) from a folder into a new book folder of the collection, and when asked also the
  text of an earlier reading (PageXML in the subfolder page/, as Loghi and Transkribus leave it);
- "tresoar": download the scans of one inventory number from the Tresoar image server;
- "text":    a book folder of the collection that Loghi has read outside this program: make the text files (txt/)
  from its PageXML, so that the book can be searched and does not have to be read again. One such job can also do
  all books of the collection ("books", with "at" as the number of the book it has come to).

Jobs run one at a time in a background thread and are kept in settings/jobs.json, so that an
interrupted job continues after a restart (files that are already there are skipped).
Only new book folders are created; existing files are never changed or deleted. A scan that has text keeps it.

A job that failed or was stopped half-way is taken up by adding the same book again (same collection, same name,
same source): only the scans that are still missing are fetched. A scan that Tresoar itself does not have (a gap
in the numbering) is named in the message and does not keep the book from being finished.

A scan whose name has a space, a bracket or another character that cannot be part of an address gets a new name
in the copy ("scan (1).jpg" becomes "scan_1.jpg"); the old and new names are kept in .loghi-studio-names.json
in the book folder. Loghi itself also stumbles on such names.
"""
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import readqueue

MIN_FREE_GB = 25            # stop before the disk is full; the setting in the tab Queue (readqueue) counts
NAMES_FILE = ".loghi-studio-names.json"
USER_AGENT = "Loghi-studio (local archive research)"
TRESOAR = "https://tresoar-images.memorix.nl/frl/thumb/{size}x{size}/"
SIZES = (1600, 2000, 3000)
IMG_EXT = (".jpg", ".jpeg")
OPEN_STATES = ("waiting", "running")
UNREACHABLE = "The image server of Tresoar cannot be reached. Try again later."


def tresoar_url(access, inv, scan, size, digits=6):
    """Scan numbers have 6 digits in most finding aids, 5 in some (e.g. 13-23 Kollumerland)."""
    n = (f"NL-0400410000/NL-0400410000_{access}/NL-0400410000_{access}_{inv:04d}/"
         f"NL-0400410000_{access}_{inv:04d}_{scan:0{digits}d}.jp2")
    return TRESOAR.format(size=size) + urllib.parse.quote(n, safe="")


def http_get(url, timeout=120):
    """Bytes of the url, False when it does not exist (404), None on network trouble."""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
            return data if len(data) > 200 else False
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    return None


def safe_names(names, name_re):
    """{original name: name in the copy}; a name that is fine stays the same, two names never become one."""
    out, taken = {}, {n.lower() for n in names if re.fullmatch(name_re, n)}
    for n in sorted(names):
        if re.fullmatch(name_re, n):
            out[n] = n
            continue
        stem, _, ext = n.rpartition(".")
        base = re.sub(r"[^\w\-]+", "_", stem).strip("_.") or "scan"
        new, k = f"{base}.{ext.lower()}", 2
        while new.lower() in taken:
            new, k = f"{base}_{k}.{ext.lower()}", k + 1
        taken.add(new.lower())
        out[n] = new
    return out


def page_files(folder):
    """{name without extension: file} of the PageXML files in the subfolder page/ of a folder with scans."""
    d = Path(folder) / "page"
    if not d.is_dir():
        return {}
    return {e.name.rpartition(".")[0]: Path(e.path) for e in os.scandir(d) if e.is_file() and e.name.lower().endswith(".xml")}


class Stopped(Exception):
    pass


class Jobs:
    def __init__(self, srv, settings_dir, fetch=http_get, min_free_gb=None):
        self.srv = srv
        self.file = Path(settings_dir) / "jobs.json"
        self.fetch = fetch
        self._min_free = min_free_gb      # None: the setting of the queue
        self.lock = threading.RLock()
        self.jobs = []
        self.wake = threading.Event()
        self.thread = None
        self.cancelled = set()
        if self.file.exists():
            try:
                self.jobs = json.loads(self.file.read_text(encoding="utf-8")).get("jobs", [])
            except ValueError:
                self.jobs = []
            for j in self.jobs:
                if j["state"] == "running":  # interrupted by a restart
                    j["state"] = "waiting"

    @property
    def min_free_gb(self):
        """GB of disk space that must stay free: the setting in the tab Queue."""
        if self._min_free is not None:
            return self._min_free
        q = getattr(self.srv, "QUEUE", None)
        return (q.data.get("min_free_gb") if q is not None else None) or MIN_FREE_GB

    @min_free_gb.setter
    def min_free_gb(self, value):
        self._min_free = value

    # ------------------------------------------------------------ bookkeeping
    def save(self):
        with self.lock:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"jobs": self.jobs[-200:]}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.file)

    def public(self):
        with self.lock:
            return [dict(j) for j in reversed(self.jobs)]

    def _book_dir(self, cid, book):
        if not isinstance(book, str) or not re.fullmatch(self.srv.NAME_RE, book) or book in (".", "..") \
                or book in self.srv.SKIP_DIRS or len(book) > 60:
            raise ValueError("The name of the book may only contain letters, digits, dot, hyphen and underscore.")
        if book.endswith("."):          # Windows drops the dot: "b." would be the folder of book b
            raise ValueError("The name of the book may not end with a dot.")
        root = self.srv.COLL.root(cid)
        if not root.is_dir():
            raise ValueError("The folder of this collection does not exist.")
        return root / book

    def _unfinished(self, cid, book, kind, source):
        """The last job for this book, when it broke off (failed or stopped) and came from the same source.
        Adding such a book again goes on where it stopped: the scans that have arrived are skipped."""
        with self.lock:
            last = next((j for j in reversed(self.jobs) if j["collection"] == cid and j["book"] == book), None)
        if last is None or last["state"] not in ("failed", "stopped") or last["kind"] != kind:
            return None
        if kind == "folder":
            def norm(p):
                return os.path.normcase(os.path.abspath(p or ""))
            return last if norm(last.get("source")) == norm(source) else None
        return last if (last.get("access"), last.get("inv")) == source else None

    @staticmethod
    def _has(job, cid, book):
        """Does this job still have to do this book, or is it doing it now?"""
        return job["state"] in OPEN_STATES and job["collection"] == cid \
            and (book in job["books"][job["at"]:] if "books" in job else job["book"] == book)

    def _check_free(self, cid, book):
        with self.lock:
            if any(self._has(j, cid, book) for j in self.jobs):
                raise ValueError(f"Book {book} is already being added.")

    def _check_new(self, cid, book, kind, source):
        """(folder of the book, the job that broke off and is taken up again or None)."""
        d = self._book_dir(cid, book)
        self._check_free(cid, book)
        earlier = self._unfinished(cid, book, kind, source)
        if d.exists() and earlier is None:
            with os.scandir(d) as it:
                if any(e.name.lower().endswith(IMG_EXT) for e in it):
                    raise ValueError(f"Book {book} already exists in this collection. Choose another name.")
        return d, earlier

    def _new(self, kind, cid, book, **extra):
        job = {"id": uuid.uuid4().hex[:10], "kind": kind, "collection": cid, "book": book, "state": "waiting",
               "done": 0, "total": None, "message": "Waiting for its turn.", "created": time.time(), **extra}
        with self.lock:
            self.jobs.append(job)
            self.save()
        self.wake.set()
        return dict(job)

    def add_folder(self, cid, book, path, read_model=None, import_page=False):
        src = Path(path or "")
        if not path or not src.is_dir():
            raise ValueError(f"This folder does not exist: {path}")
        files = [e for e in os.scandir(src) if e.is_file() and e.name.lower().endswith(IMG_EXT)]
        if not files:
            raise ValueError("There are no scans (jpg files) in this folder.")
        dest, _ = self._check_new(cid, book, "folder", str(src))
        if import_page and self.srv.QUEUE is not None and self.srv.QUEUE.is_open(cid, book):
            raise ValueError(f"Book {book} is already in the queue.")
        if dest.resolve() == src.resolve():
            raise ValueError("This folder already is a book in this collection.")
        pages = page_files(src) if import_page else {}
        need = (sum(e.stat().st_size for e in files) + sum(p.stat().st_size for p in pages.values())) / 1e9
        free = shutil.disk_usage(dest.parent).free / 1e9
        if free - need < self.min_free_gb:
            raise ValueError(f"Not enough disk space: {need:.1f} GB needed, {free:.0f} GB free ({self.min_free_gb} GB must stay free).")
        return self._new("folder", cid, book, source=str(src), total=len(files), read_model=read_model,
                         import_page=bool(import_page))

    def takes_text(self, cid, book, but=None):
        """Is a job waiting or running that takes over text for this book? (`but`: leave out the job with this id)"""
        with self.lock:
            return any(self._has(j, cid, book) and j["id"] != but and (j["kind"] == "text" or j.get("import_page"))
                       for j in self.jobs)

    def _pages_without_text(self, book):
        """{scan: PageXML} of the scans in a book folder that have a PageXML but no text file. Left out: files that
        were looked at before and held no text."""
        pages = page_files(book)
        if not pages:
            return {}
        have = {e.name[:-4] for e in os.scandir(book / "txt")} if (book / "txt").is_dir() else set()
        scans = {e.name.rpartition(".")[0] for e in os.scandir(book)
                 if e.name.lower().endswith(IMG_EXT) and re.fullmatch(self.srv.NAME_RE, e.name)}
        empty = readqueue.read_marker(book).get("no_text", {})
        return {s: p for s, p in pages.items() if s in scans - have and p.suffix == ".xml"
                and (s not in empty or empty[s] != int(p.stat().st_mtime))}

    def with_text(self, cid):
        """The books of a collection that were read outside this program: [{"name", "scans", "pages"}]."""
        with self.lock:
            jobs = [dict(j) for j in self.jobs if j["state"] in OPEN_STATES]
        root, out = self.srv.COLL.root(cid), []
        for v in self.srv.list_volumes(cid):
            if v["txt"] >= v["scans"] or v["state"] == "running" or v["queued"] \
                    or any(self._has(j, cid, v["name"]) for j in jobs):
                continue
            try:
                n = len(self._pages_without_text(root / v["name"]))
            except OSError:             # one folder that cannot be opened does not hide the other books
                continue
            if n:
                out.append({"name": v["name"], "scans": v["scans"], "pages": n})
        return out

    def add_text(self, cid, book, read_model=None):
        d = self._book_dir(cid, book)
        if not d.is_dir():
            raise KeyError("invalid book name")
        self._check_free(cid, book)
        if self.srv.QUEUE is not None and self.srv.QUEUE.is_open(cid, book):
            raise ValueError(f"Book {book} is already in the queue.")
        pages = self._pages_without_text(d)
        if not pages:
            raise ValueError(f"Book {book} has no text to take over.")
        return self._new("text", cid, book, total=len(pages), read_model=read_model)

    def add_all_text(self, cid, read_model=None):
        """One job for all books of the collection that were read outside this program."""
        books = [b["name"] for b in self.with_text(cid)]
        if not books:
            raise ValueError("No book of this collection has text to take over.")
        return self._new("text", cid, "", books=books, at=0, total=len(books), read_model=read_model)

    def add_tresoar(self, cid, access, inv, book=None, size=2000, read_model=None):
        if not isinstance(access, str) or not re.fullmatch(r"\d{1,3}(-\d{1,3}[a-z]?)?", access.strip()):
            raise ValueError("The finding aid number (toegang) must look like 13-07.")
        try:
            inv = int(str(inv).strip())
        except ValueError:
            raise ValueError("The inventory number must be a number.")
        if not 1 <= inv <= 9999:
            raise ValueError("The inventory number must be between 1 and 9999.")
        if int(size) not in SIZES:
            raise ValueError("Unknown scan size.")
        book = (book or "").strip() or f"{inv:04d}"
        _, earlier = self._check_new(cid, book, "tresoar", (access.strip(), inv))
        if earlier:                 # the missing scans come at the size of the scans that are there
            size = earlier.get("size", size)
        return self._new("tresoar", cid, book, access=access.strip(), inv=inv, size=int(size), read_model=read_model)

    def cancel(self, jid):
        with self.lock:
            job = self._get(jid)
            if job["state"] not in OPEN_STATES:
                raise ValueError("This job is no longer running.")
            self.cancelled.add(jid)
            if job["state"] == "waiting":
                job.update(state="stopped", message="Stopped before the job began.")
                self.save()
            return dict(job)

    def _get(self, jid):
        for j in self.jobs:
            if j["id"] == jid:
                return j
        raise KeyError("unknown job")

    # ------------------------------------------------------------ running
    def _set(self, job, **kw):
        with self.lock:
            job.update(kw)

    def _guard(self, job, dest):
        if job["id"] in self.cancelled:
            raise Stopped("Stopped at your request. What has arrived is kept.")
        if shutil.disk_usage(dest.parent).free / 1e9 < self.min_free_gb:
            raise Stopped(f"Stopped: less than {self.min_free_gb} GB of disk space is free.")

    def _take_text(self, job, dest, pages, which=""):
        """Text of an earlier reading into the book: `pages` is {scan: PageXML}, in the book itself or elsewhere. A
        scan that has text here keeps it, so what was read or checked in the meantime is never replaced.
        Gives (scans that got text, those of them without lines, scans whose file has nothing to take over)."""
        (dest / "page").mkdir(exist_ok=True)
        (dest / "txt").mkdir(exist_ok=True)
        taken, empty, blank = [], {}, {}

        def keep(scan, xml, text):
            own = dest / "page" / f"{scan}.xml"
            if xml != own:
                tmp = dest / "page" / f"{scan}.xml.part"
                shutil.copyfile(xml, tmp)
                os.replace(tmp, own)
            tmp = dest / "txt" / f"{scan}.txt.part"
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, dest / "txt" / f"{scan}.txt")       # last: a scan with a text file is ready
            taken.append(scan)

        try:
            for i, (scan, xml) in enumerate(sorted(pages.items())):
                self._guard(job, dest)
                own = dest / "page" / f"{scan}.xml"
                if (dest / "txt" / f"{scan}.txt").exists():
                    continue
                if own.exists():
                    xml = own
                text = readqueue.page_text(xml)
                if text is None:
                    empty[scan] = int(xml.stat().st_mtime)
                elif text == "":
                    blank[scan] = xml
                else:
                    keep(scan, xml, text)
                if i % 10 == 9:
                    self._set(job, message=f"Taking over the text: {which}{i + 1} of {len(pages)} scans.")
            # a page without lines is only an empty page when that reading gave text for other pages (see page_text)
            finished = bool(taken or readqueue.read_marker(dest).get("imported"))
            for scan, xml in blank.items():
                if finished:
                    keep(scan, xml, "\n")
                else:
                    empty[scan] = int(xml.stat().st_mtime)
        finally:
            if taken or empty:
                marker = readqueue.read_marker(dest)
                marker.setdefault("imported", {}).update({s: time.strftime("%Y-%m-%d") for s in taken})
                if job["kind"] == "text":
                    marker.setdefault("no_text", {}).update(empty)
                readqueue.write_marker(dest, marker)
            if taken and getattr(self.srv, "NAMES", None) is not None:
                self.srv.NAMES.trigger()
        return len(taken), len(blank) if finished else 0, len(empty)

    @staticmethod
    def _text_message(n, blank, empty):
        msg = f"{n} scan{'s' if n != 1 else ''} got the text of an earlier reading." if n else "There was no text to take over."
        if blank:
            msg += f" On {blank} of them Loghi found no lines."
        if empty:
            msg += (f" For {empty} scan{'s' if empty != 1 else ''} the folder page has a file, but without text "
                    "that can be taken over.")
        return msg

    def _run_folder(self, job, dest):
        src = Path(job["source"])
        files = sorted(e.name for e in os.scandir(src) if e.is_file() and e.name.lower().endswith(IMG_EXT))
        names = safe_names(files, self.srv.NAME_RE)
        renamed = {new: old for old, new in names.items() if new != old}
        self._set(job, total=len(files))
        dest.mkdir(exist_ok=True)
        if renamed:
            (dest / NAMES_FILE).write_text(json.dumps({"names in the copy": renamed}, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
        for i, name in enumerate(files):
            self._guard(job, dest)
            target = dest / names[name]
            if not target.exists() or target.stat().st_size != (src / name).stat().st_size:
                tmp = dest / (names[name] + ".part")
                shutil.copyfile(src / name, tmp)
                os.replace(tmp, target)
            self._set(job, done=i + 1, message=f"Copying: {i + 1} of {len(files)} scans.")
        msg = f"Done: {len(files)} scans copied."
        if renamed:
            msg += (f" {len(renamed)} got a name without spaces or brackets in the copy; the old names are in "
                    f"{NAMES_FILE} in the book folder.")
        msg += " The original folder was not changed."
        if job.get("import_page"):
            found = page_files(src)
            stems = {names[f].rpartition(".")[0]: found.get(f.rpartition(".")[0]) for f in files}
            pages = {new: xml for new, xml in stems.items() if xml}
            msg += " " + self._text_message(*(self._take_text(job, dest, pages) if pages else (0, 0, 0)))
        return msg

    def _exists(self, job, scan):
        return self.fetch(tresoar_url(job["access"], job["inv"], scan, 80, job.get("digits", 6)), 30)

    def _near(self, job, scan):
        """Is this scan online, or one of the three after it? The numbering at Tresoar has a gap now and then
        (13-16 inv. 241 has no scan 154); without this look ahead a gap would be taken for the end of the book."""
        for s in range(scan, scan + 4):
            found = self._exists(job, s)
            if found is None:       # network trouble is not "past the end": the book would be cut short
                raise RuntimeError(UNREACHABLE)
            if found:
                return True
        return False

    def _count(self, job):
        """Number of the last scan online (binary search with tiny images); 0 = not online, None = network trouble."""
        # Scan 1 is sometimes missing at Tresoar (13-43 inv. 4, 7, 126 and 127 start at scan 2), so the first
        # four scans are tried before a book is called "not online".
        first = False
        for digits in (6, 5, 4):
            job["digits"] = digits
            for scan in range(1, 5):
                found = self._exists(job, scan)
                if found is None:
                    return None
                if found:
                    first = True
                    break
            if first:
                break
        if not first:
            return 0
        lo, hi = 1, 2
        while self._near(job, hi):
            lo, hi = hi, hi * 2
            if hi > 20000:
                break
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self._near(job, mid):
                lo = mid
            else:
                hi = mid
        return lo

    def _run_tresoar(self, job, dest):
        self._set(job, message="Counting the scans that are online.")
        total = self._count(job)
        if total is None:
            raise RuntimeError(UNREACHABLE)
        if total == 0:
            raise RuntimeError(f"Finding aid {job['access']}, inventory number {job['inv']} is not online at Tresoar.")
        self._set(job, total=total)
        dest.mkdir(exist_ok=True)
        failed, absent = [], []

        def one(scan):
            """True: the scan is there. False: Tresoar does not have it (404). None: network trouble."""
            target = dest / f"{scan:06d}.jpg"
            if target.exists() and target.stat().st_size > 1000:
                return True
            data = self.fetch(tresoar_url(job["access"], job["inv"], scan, job["size"], job.get("digits", 6)))
            if not data:
                return data
            tmp = dest / f"{scan:06d}.jpg.part"
            tmp.write_bytes(data)
            os.replace(tmp, target)
            return True

        with ThreadPoolExecutor(4) as ex:
            for start in range(1, total + 1, 8):
                self._guard(job, dest)
                batch = list(range(start, min(start + 8, total + 1)))
                for scan, ok in zip(batch, ex.map(one, batch)):
                    if ok is None:
                        failed.append(scan)
                    elif not ok:
                        absent.append(scan)
                self._set(job, done=batch[-1], message=f"Downloading: {batch[-1]} of {total} scans.")
        # A scan that Tresoar does not have is a gap in the numbering: it will never come, so it must not keep the
        # book from being finished. Asked once more at the end, and only believed while the last scan still answers:
        # a server that is out of order for a moment says "not there" for every scan.
        if absent:
            again = {scan: one(scan) for scan in absent}
            failed += [s for s, ok in again.items() if ok is None]
            absent = [s for s, ok in again.items() if ok is False]
            if absent and not self._exists(job, total):
                failed, absent = sorted(failed + absent), []
        if failed:
            raise RuntimeError(f"{len(failed)} of {total} scans failed (first: scan {failed[0]}). "
                               "Add the book again to fetch only the missing scans.")
        got = total - len(absent)
        (dest / ".dl_done").write_text(str(got))
        self._set(job, absent=absent)
        if len(absent) == 1:
            return f"Done: {got} scans downloaded. Scan {absent[0]} is not online at Tresoar."
        if absent:
            numbers = ", ".join(map(str, absent[:20])) + (", …" if len(absent) > 20 else "")
            return f"Done: {got} scans downloaded. {len(absent)} scans are not online at Tresoar: {numbers}."
        return f"Done: {got} scans downloaded."

    def _run_all_text(self, job):
        """The text of all books in job["books"]. A book that fails does not stop the others. What was done is kept with
        the job, so that after a restart it goes on with the next book and still counts right."""
        books = job["books"]
        got = dict(job.get("got") or {k: 0 for k in ("taken", "blank", "empty", "done", "queued", "left")})
        failed = list(job.get("failed") or [])
        for i in range(job["at"], len(books)):
            self._set(job, message=f"Taking over the text: book {i + 1} of {len(books)}.")
            try:
                dest = self._book_dir(job["collection"], books[i])
                counts = self._take_text(job, dest, self._pages_without_text(dest), f"book {i + 1} of {len(books)}, ")
                got[self._after(job, books[i], dest, True)[0]] += 1
                for k, n in zip(("taken", "blank", "empty"), counts):
                    got[k] += n
            except Stopped:
                raise
            except Exception as e:
                failed.append([books[i], str(e).strip("'\"")])
            self._set(job, at=i + 1, done=i + 1, got=dict(got), failed=list(failed))
            self.save()
        msg = self._text_message(got["taken"], got["blank"], got["empty"])
        for k, one, more in (("done", "1 book has text for all scans now (state: done).", "books have text for all scans now (state: done)."),
                             ("queued", "1 book is now in the reading queue.", "books are now in the reading queue."),
                             ("left", "1 book has scans that still have to be read.", "books have scans that still have to be read.")):
            if got[k]:
                msg += " " + (one if got[k] == 1 else f"{got[k]} {more}")
        if failed:
            msg += (f" {len(failed)} book{'s' if len(failed) != 1 else ''} could not be done. "
                    f"The first is book {failed[0][0]}: {failed[0][1]}")
            if len(failed) == len(books):
                raise RuntimeError(msg)
        return msg

    def _after(self, job, book, dest, text):
        """What becomes of a book when its scans, or its text (`text`), are there: ("done" | "queued" | "left", message)."""
        state = readqueue.scan_state(dest) if text else None
        if state and not state["todo"] and not state["skipped"]:
            (dest / "txt" / ".done").touch()
            return "done", "All scans of the book have text now (state: done)."
        if job.get("read_model"):
            try:
                self.srv.QUEUE.add(job["collection"], book, job["read_model"], job=job["id"])
                return "queued", "The book is now in the reading queue."
            except (KeyError, ValueError) as e:
                return "left", f"It could not be put in the reading queue: {str(e).strip(chr(39))}"
        if state and len(state["todo"]) < len(state["scans"]):
            return "left", "The other scans still have to be read."
        return "left", "The book is now in the list with the state to do."

    def _run(self, job):
        self._set(job, state="running", message="Running.")
        try:
            if "books" in job:
                msg = self._run_all_text(job)
            else:
                dest = self._book_dir(job["collection"], job["book"])
                if job["kind"] == "text":
                    msg = self._text_message(*self._take_text(job, dest, self._pages_without_text(dest)))
                else:
                    msg = self._run_folder(job, dest) if job["kind"] == "folder" else self._run_tresoar(job, dest)
                self.srv._vol_cache.pop(job["collection"], None)
                msg += " " + self._after(job, job["book"], dest, job["kind"] == "text" or job.get("import_page"))[1]
            self._set(job, state="done", message=msg)
        except Stopped as e:
            self._set(job, state="stopped", message=str(e))
        except Exception as e:
            self._set(job, state="failed", message=str(e).strip("'\""))
        self.cancelled.discard(job["id"])
        self.srv._vol_cache.pop(job["collection"], None)
        self.save()

    def run_pending(self):
        while True:
            with self.lock:
                job = next((j for j in self.jobs if j["state"] == "waiting"), None)
            if job is None:
                return
            self._run(job)

    def _loop(self):
        while True:
            self.wake.wait(60)
            self.wake.clear()
            self.run_pending()

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()
        self.wake.set()
