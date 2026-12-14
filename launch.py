"""Start and stop Loghi-studio on this computer.

    python launch.py start [port] [--no-browser]    start it when it is not running yet, wait until it answers,
                                                    and open it in the browser
    python launch.py stop [port] [--force]          stop it; while a book is being read it asks first
    python launch.py status [port]                  is it running, and is a book being read

start_loghi_studio.bat/.sh and stop_loghi_studio.bat/.sh call this. The messages follow the language of the
computer (Dutch, Frisian, otherwise English). Only the standard library is used.

A new copy of Loghi-studio (a new version unpacked next to the old one) has no settings yet. At its first start
it looks for an earlier copy in the same folder and offers to copy that copy's settings, so the collections, the
lists of names and the checked lines come along. The earlier copy is not changed.
"""
import json
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 8771
START_WAIT = 90             # seconds a start may take
STOP_WAIT = 20              # seconds a stop may take
ERR = Path(os.environ.get("LOGHI_STUDIO_CACHE") or HERE / "cache") / "server.err"     # what the server says when it fails
ERR_MAX = 1_000_000         # bytes of server.err before it moves to server.err.old; every start adds to it

TEXT = {
    "old_python": ("Loghi-studio needs Python 3.10 or newer; this is Python {0}.",
                   "Loghi-studio heeft Python 3.10 of nieuwer nodig; dit is Python {0}.",
                   "Loghi-studio hat Python 3.10 of nijer nedich; dit is Python {0}."),
    "running": ("Loghi-studio is already running: {0}",
                "Loghi-studio draait al: {0}",
                "Loghi-studio draait al: {0}"),
    "other_copy": ("Another copy of Loghi-studio already runs on port {0}: {1}\nStop that one first with its own stop_loghi_studio, then start this copy again.",
                   "Er draait al een andere kopie van Loghi-studio op poort {0}: {1}\nStop die eerst met zijn eigen stop_loghi_studio en start deze kopie daarna opnieuw.",
                   "Der draait al in oare kopy fan Loghi-studio op poarte {0}: {1}\nStopje dy earst mei syn eigen stop_loghi_studio en start dizze kopy dêrnei op 'e nij."),
    "pillow_tip": ("Tip: install Pillow (button in the tab Check, or: python -m pip install pillow). With it, small scans are read enlarged, which gives much more text in small writing.",
                   "Tip: installeer Pillow (knop in het tabblad Controle, of: python -m pip install pillow). Daarmee worden kleine scans vergroot gelezen, wat bij klein handschrift veel meer tekst oplevert.",
                   "Tip: ynstallearje Pillow (knop yn it ljepblêd Kontrôle, of: python -m pip install pillow). Dêrmei wurde lytse scans fergrutte lêzen, wat by lyts hânskrift folle mear tekst opleveret."),
    "port_taken": ("Port {0} is in use by another program. Start Loghi-studio on another port, for example: start_loghi_studio {1}",
                   "Poort {0} is in gebruik door een ander programma. Start Loghi-studio op een andere poort, bijvoorbeeld: start_loghi_studio {1}",
                   "Poarte {0} is yn gebrûk troch in oar programma. Start Loghi-studio op in oare poarte, bygelyks: start_loghi_studio {1}"),
    "starting": ("Starting Loghi-studio…", "Loghi-studio wordt gestart…", "Loghi-studio wurdt start…"),
    "started": ("Loghi-studio runs at {0}\nYou can close this window; Loghi-studio keeps running. Stop it with stop_loghi_studio.",
                "Loghi-studio draait op {0}\nJe kunt dit venster sluiten; Loghi-studio blijft draaien. Stoppen doe je met stop_loghi_studio.",
                "Loghi-studio draait op {0}\nJo kinne dit finster slute; Loghi-studio bliuwt draaien. Stopje dogge jo mei stop_loghi_studio."),
    "failed": ("Loghi-studio did not start. What it said (also in {0}):",
               "Loghi-studio is niet gestart. Wat het meldde (staat ook in {0}):",
               "Loghi-studio is net start. Wat it meldde (stiet ek yn {0}):"),
    "slow": ("Loghi-studio did not answer within {0} seconds. It may still be starting; try {1} in a moment, or look in {2}.",
             "Loghi-studio antwoordde niet binnen {0} seconden. Misschien start het nog; probeer {1} zo meteen, of kijk in {2}.",
             "Loghi-studio antwurde net binnen {0} sekonden. Miskien start it noch; besykje {1} aanstons, of sjoch yn {2}."),
    "not_running": ("Loghi-studio is not running (port {0}).",
                    "Loghi-studio draait niet (poort {0}).",
                    "Loghi-studio draait net (poarte {0})."),
    "reading": ("Loghi is reading book {0} now. Stopping breaks off the scans that are being read (at most one chunk);\n"
                "they are read again at the next start.",
                "Loghi leest nu boek {0}. Stoppen breekt de scans af die nu gelezen worden (hooguit één portie);\n"
                "die worden bij de volgende start opnieuw gelezen.",
                "Loghi lêst no boek {0}. Stopjen brekt de scans ôf dy't no lêzen wurde (op syn heechst ien porsje);\n"
                "dy wurde by de folgjende start op 'e nij lêzen."),
    "ask_stop": ("Stop anyway? (y/n) ", "Toch stoppen? (j/n) ", "Dochs stopje? (j/n) "),
    "not_stopped": ("Loghi-studio was not stopped.", "Loghi-studio is niet gestopt.", "Loghi-studio is net stoppe."),
    "stopping": ("Stopping Loghi-studio…", "Loghi-studio wordt gestopt…", "Loghi-studio wurdt stoppe…"),
    "stopped": ("Loghi-studio has stopped.", "Loghi-studio is gestopt.", "Loghi-studio is stoppe."),
    "killed": ("Loghi-studio did not answer, so it was ended.",
               "Loghi-studio antwoordde niet en is daarom beëindigd.",
               "Loghi-studio antwurde net en is dêrom beëinige."),
    "stop_failed": ("Loghi-studio could not be stopped. Restart the computer, or end python in the Task Manager.",
                    "Loghi-studio kon niet gestopt worden. Herstart de computer, of beëindig python in Taakbeheer.",
                    "Loghi-studio koe net stoppe wurde. Start de kompjûter op 'e nij, of beëinigje python yn Taakbehear."),
    "status_reading": ("Loghi-studio is running at {0}; Loghi is reading book {1}.",
                       "Loghi-studio draait op {0}; Loghi leest boek {1}.",
                       "Loghi-studio draait op {0}; Loghi lêst boek {1}."),
    "settings_found": ("This copy of Loghi-studio has no settings yet. An earlier copy was found:\n  {0}\n"
                       "  (collections: {1}, books with checked lines: {2})\n"
                       "Copy its settings to this copy, so you can go on where you were? The earlier copy is not changed.",
                       "Deze kopie van Loghi-studio heeft nog geen instellingen. Er is een eerdere kopie gevonden:\n  {0}\n"
                       "  (collecties: {1}, boeken met nagekeken regels: {2})\n"
                       "De instellingen daarvan naar deze kopie kopiëren, zodat je verder kunt waar je was? De eerdere kopie blijft zoals hij is.",
                       "Dizze kopy fan Loghi-studio hat noch gjin ynstellings. Der is in eardere kopy fûn:\n  {0}\n"
                       "  (kolleksjes: {1}, boeken mei neisjoene rigels: {2})\n"
                       "De ynstellings dêrfan nei dizze kopy kopiearje, sadat jo fierder kinne dêr't jo wiene? De eardere kopy bliuwt sa't er is."),
    "ask_copy": ("Copy the settings? (y/n) ", "Instellingen kopiëren? (j/n) ", "Ynstellings kopiearje? (j/n) "),
    "copied": ("The settings were copied. Remove the earlier copy only when everything works here.",
               "De instellingen zijn gekopieerd. Haal de eerdere kopie pas weg als hier alles werkt.",
               "De ynstellings binne kopiearre. Helje de eardere kopy pas fuort as hjir alles wurket."),
    "fresh": ("Loghi-studio starts without settings: open the tab Collections to add a folder with books.",
              "Loghi-studio start zonder instellingen: open het tabblad Collecties om een map met boeken toe te voegen.",
              "Loghi-studio start sûnder ynstellings: iepenje it ljepblêd Kolleksjes om in map mei boeken ta te foegjen."),
}


def language():
    """0 English, 1 Dutch, 2 Frisian: the language of the computer."""
    code = (os.environ.get("LOGHI_STUDIO_LANG") or os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    if not code and sys.platform == "win32":
        try:
            import ctypes
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            code = {0x13: "nl", 0x62: "fy"}.get(lid, "en")
        except (AttributeError, OSError):
            code = "en"
    return 2 if code.startswith("fy") else 1 if code.startswith("nl") else 0


LANG = language()


def t(key, *args):
    return TEXT[key][LANG].format(*args)


def ask(question):
    """True for yes; False for no, or when nobody can answer (no console)."""
    if not sys.stdin or not sys.stdin.isatty():
        return False
    try:
        return input(question).strip().lower()[:1] in ("y", "j")
    except EOFError:
        return False


def pid_file(port):
    return Path(tempfile.gettempdir()) / f"loghi-studio-{port}.pid"


def call(port, path, body=None, timeout=3):
    """The answer of the server as JSON, or None when it does not answer."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return dict(json.loads(e.read().decode("utf-8")), status=e.code)
        except ValueError:
            return {"status": e.code}
    except (OSError, ValueError):
        return None


def is_loghi(port):
    v = call(port, "/api/version")
    return bool(v and v.get("version"))


def running_copy(port):
    """The program folder of the Loghi-studio that runs on the port, from the pid file it wrote; None if unknown."""
    try:
        return Path(json.loads(pid_file(port).read_text(encoding="utf-8"))["program"]).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        return None


def port_in_use(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def reading(port):
    """The book Loghi is reading now, or None."""
    q = call(port, "/api/queue") or {}
    run = next((i for i in q.get("items", []) if i.get("state") == "running"), None)
    return f"{run.get('book')} ({run.get('collection')})" if run else None


# ---------------------------------------------------------------- settings of an earlier copy
def earlier_copies(here=HERE):
    """Other copies of Loghi-studio in the same folder that have settings, the most recently used first."""
    found = []
    try:
        siblings = list(here.parent.iterdir())
    except OSError:
        return []
    for d in siblings:
        try:
            if d.resolve() == here.resolve() or not (d / "server.py").is_file():
                continue
            cols = d / "settings" / "collections.json"
            if cols.is_file():
                found.append((cols.stat().st_mtime, d))
        except OSError:
            continue
    return [d for _, d in sorted(found, reverse=True)]


def describe(copy):
    """(collections, books with checked lines) of a copy."""
    try:
        n = len(json.loads((copy / "settings" / "collections.json").read_text(encoding="utf-8")).get("collections", []))
    except (OSError, ValueError, AttributeError):
        n = 0
    books = sum(1 for _ in (copy / "settings" / "corrections").glob("*/*.jsonl"))
    return n, books


def take_over_settings(here=HERE, answer=ask, env=os.environ):
    """At the first start of a new copy: offer the settings of an earlier copy. True when they were copied."""
    if env.get("LOGHI_STUDIO_SETTINGS") or (here / "settings").exists():
        return False
    copies = earlier_copies(here)
    if not copies:
        return False
    old = copies[0]
    print(t("settings_found", old, *describe(old)))
    if not answer(t("ask_copy")):
        print(t("fresh"))
        return False
    shutil.copytree(old / "settings", here / "settings")
    print(t("copied"))
    return True


# ---------------------------------------------------------------- start, stop, status
def start(port, browser=True):
    url = f"http://127.0.0.1:{port}/"
    if sys.version_info < (3, 10):
        print(t("old_python", sys.version.split()[0]))
        return 1
    if is_loghi(port):
        other = running_copy(port)
        if other and other != HERE.resolve():
            print(t("other_copy", port, other))
            return 1
        print(t("running", url))
        if browser:
            webbrowser.open(url)
        return 0
    if port_in_use(port):
        print(t("port_taken", port, port + 1))
        return 1
    take_over_settings()
    print(t("starting"))
    flags, extra = 0, {}
    if sys.platform == "win32":     # on its own, without a window: closing this window does not stop it
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        extra["start_new_session"] = True
    ERR.parent.mkdir(parents=True, exist_ok=True)
    try:
        if ERR.exists() and ERR.stat().st_size > ERR_MAX:
            os.replace(ERR, ERR.with_name(ERR.name + ".old"))
    except OSError:
        pass
    mark = f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} start on port {port}"
    with open(ERR, "ab") as err:
        err.write((mark + "\n").encode("utf-8"))
        err.flush()
        p = subprocess.Popen([sys.executable, str(HERE / "server.py"), str(port)], cwd=str(HERE), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=err, creationflags=flags,
                             env=dict(os.environ, PYTHONIOENCODING="utf-8"), **extra)
    end = time.time() + START_WAIT
    while time.time() < end:
        if p.poll() is not None:
            print(t("failed", ERR))
            try:
                text = ERR.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            lines = text[text.rfind(mark) + len(mark):].strip().splitlines() if mark in text else []
            print("\n".join("  " + x for x in lines[-15:]))
            return 1
        if is_loghi(port):
            print(t("started", url))
            if importlib.util.find_spec("PIL") is None:
                print(t("pillow_tip"))
            if browser:
                webbrowser.open(url)
            return 0
        time.sleep(0.5)
    print(t("slow", START_WAIT, url, ERR))
    return 1


def port_owner(port):
    """The process that listens on this port, or None when that cannot be found out."""
    try:
        if sys.platform == "win32":
            out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=20,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            for line in out.splitlines():
                parts = line.split()
                # a port that listens has no other side yet (the word LISTENING is translated on some computers)
                if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[2] in ("0.0.0.0:0", "[::]:0"):
                    return int(parts[4])
            return None
        if Path("/proc/net/tcp").exists():      # Linux: from /proc, so no lsof is needed
            return _proc_port_owner(port)
        out = subprocess.run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True, timeout=20).stdout
        return int(out.split()[0]) if out.split() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _proc_port_owner(port):
    """Linux: the socket that listens on the port (state 0A in /proc/net/tcp and tcp6), then the process that
    holds that socket. Processes of other users cannot be looked into; then None."""
    inodes = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            rows = Path(table).read_text().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            f = row.split()
            if len(f) > 9 and f[3] == "0A" and int(f[1].rsplit(":", 1)[1], 16) == port:
                inodes.add(f"socket:[{f[9]}]")
    if not inodes:
        return None
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            for fd in (proc / "fd").iterdir():
                if os.readlink(fd) in inodes:
                    return int(proc.name)
        except OSError:
            continue
    return None


def _end(port):
    """End the server of this copy that holds the port but does not answer. Only when the pid file it wrote names
    the process that really listens on the port: an old pid file may name another program by now. True when ended."""
    try:
        info = json.loads(pid_file(port).read_text(encoding="utf-8"))
        if Path(info["program"]).resolve() != HERE.resolve() or port_owner(port) != int(info["pid"]):
            return False
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(int(info["pid"])), "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.kill(int(info["pid"]), 15)
    except (OSError, ValueError, KeyError, TypeError):
        return False
    for _ in range(STOP_WAIT * 2):
        if not port_in_use(port):
            pid_file(port).unlink(missing_ok=True)
            return True
        time.sleep(0.5)
    return False


def stop(port, force=False, answer=ask):
    if not is_loghi(port):
        if port_in_use(port) and _end(port):        # it holds the port but does not answer
            print(t("killed"))
            return 0
        print(t("not_running", port))
        return 0
    if not force:       # the server itself knows best whether Loghi is reading: it answers 409 then
        r = call(port, "/api/shutdown", {}, timeout=30)
        if r and r.get("status") == 409:
            print(t("reading", r.get("reading") or "?"))
            if not answer(t("ask_stop")):
                print(t("not_stopped"))
                return 1
            force = True
    print(t("stopping"))
    if force:
        call(port, "/api/shutdown", {"force": True}, timeout=30)
    for _ in range(STOP_WAIT * 2):
        if not port_in_use(port):
            print(t("stopped"))
            return 0
        time.sleep(0.5)
    if _end(port):
        print(t("killed"))
        return 0
    print(t("stop_failed"))
    return 1


def status(port):
    url = f"http://127.0.0.1:{port}/"
    if not is_loghi(port):
        print(t("not_running", port))
        return 1
    book = reading(port)
    print(t("status_reading", url, book) if book else t("running", url))
    return 0


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    what = args[0] if args else "start"
    port = int(args[1]) if len(args) > 1 and args[1].isdigit() else PORT
    if what == "start":
        return start(port, browser="--no-browser" not in argv)
    if what == "stop":
        return stop(port, force="--force" in argv)
    if what == "status":
        return status(port)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
