"""Tests for server.py on a small fake collection in a temp folder (no real scans are touched).

Run:  python -m unittest discover -s tests -v
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import importlib.util
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["LOGHI_STUDIO_SETTINGS"] = str(Path(TMP.name) / "settings")
os.environ["LOGHI_STUDIO_CACHE"] = str(Path(TMP.name) / "cache")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402
import readqueue  # noqa: E402


def page_xml(stem, text=None, lines=True, maker="laypa"):
    """PageXML as Loghi writes it: with a line and its text, a line without text, or no line at all."""
    line = ""
    if lines:
        eq = f'<TextEquiv conf="0.9"><Unicode>{text}</Unicode></TextEquiv>' if text else ""
        line = f'<TextRegion id="r1"><TextLine id="l1"><Coords points="1,1 9,1 9,9 1,9"/>{eq}</TextLine></TextRegion>'
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2013-07-15">'
            f'<Metadata><Creator>{maker}</Creator></Metadata>'
            f'<Page imageFilename="{stem}.jpg" imageWidth="10" imageHeight="10">{line}</Page></PcGts>')


class FakeEngine:
    """Stands in for Docker: writes the files the Loghi steps would write."""

    def __init__(self):
        self.calls, self.events = [], []
        self.fail, self.blank, self.no_text = set(), set(), set()
        self.down = self.busy = False

    def available(self):
        return "Docker is not running." if self.down else None

    def others(self):
        return self.busy

    def run(self, name, image, opts, cmd, work, cpus, log):
        suffix, work = name.rsplit("-", 1)[1], Path(work)
        stems = sorted(f.stem for f in work.glob("*.jpg"))
        self.calls.append((suffix, stems, cpus))
        card = "--gpus" in opts
        self.on_card.append((suffix, card))
        if self.down:
            return 1
        half = {"lines": work / "page" / "half.xml", "htr": work / "tmp" / "results.txt"}.get(suffix)
        if half is not None and half.exists():
            self.leftovers.append(suffix)
        if card and suffix in self.card_fails:      # stops halfway
            half.parent.mkdir(exist_ok=True)
            half.write_text("half")
            return 1
        if card and suffix in self.card_lies:       # says that all went well, but leaves nothing behind
            return 0
        if suffix == "lines":
            if self.fail & set(stems):
                return 1
            (work / "page").mkdir(exist_ok=True)
            for s in stems:
                (work / "page" / f"{s}.xml").write_text(page_xml(s, lines=s not in self.blank), encoding="utf-8")
        elif suffix == "cut":
            for s in stems:
                if s not in self.blank:
                    (work / "tmp" / "imagesnippets" / s).mkdir()
                    (work / "tmp" / "imagesnippets" / s / "l1.png").write_bytes(b"png")
        elif suffix == "traincut":          # the training set: one line image and its text per line of the ground truth
            import re
            for xml in sorted((work / "gt" / "page").glob("*.xml")):
                d = work / "lines" / xml.stem
                d.mkdir(parents=True)
                for lid, text in re.findall(r'<TextLine id="([^"]+)">.*?<Unicode>(.*?)</Unicode>', xml.read_text(encoding="utf-8"), re.S):
                    (d / f"{xml.stem}-{lid}.png").write_bytes(b"png")
                    (d / f"{xml.stem}-{lid}.txt").write_text(text, encoding="utf-8")
        elif suffix == "htr":
            (work / "tmp" / "results.txt").write_text("read\n")
        elif suffix == "merge":
            for s in stems:
                if s not in self.blank and s not in self.no_text:
                    (work / "page" / f"{s}.xml").write_text(page_xml(s, f"text of scan {s}"), encoding="utf-8")
        return 0

    def pause(self, name):
        self.events.append(("pause", name))

    def unpause(self, name):
        self.events.append(("unpause", name))

    def set_cpus(self, name, cpus):
        self.events.append(("cpus", cpus))

    def kill(self, name):
        self.events.append(("kill", name))

    def cleanup(self):
        self.events.append(("cleanup",))

    card = "none"               # what gpu() says; card_fails, card_lies: steps that go wrong on the card
    card_fails, card_lies, on_card = (), (), []
    card_asked, leftovers = 0, []

    def gpu(self, probe=True):
        if not probe:           # switched off: only the name of the card, no container
            return {"state": "none" if self.card == "none" else "unknown", "cards": [{"name": "NVIDIA Test 1", "mem": None}], "why": None}
        self.card_asked += 1
        cards = [] if self.card == "none" else [{"name": "NVIDIA Test 1", "mem": 8 * 10**9}]
        return {"state": self.card, "cards": cards, "why": "driver" if self.card == "refused" else None}

    images = None               # name -> size in bytes; None: all three are there
    pull_fails = None           # an image whose download fails

    def info(self):
        if self.down:
            return {"found": True, "running": False}
        return {"found": True, "running": True, "version": "29.0.0", "arch": "x86_64", "os": "linux", "cpus": 16, "mem": 8 * 10**9}

    def image_size(self, image):
        if self.down:
            return None
        return (self.images or {}).get(image) if self.images is not None else 10**9

    def pull(self, image, log, seen=None):
        lines = ["2.3.2: Pulling from " + image.split(":")[0], "aaaaaa111111: Already exists",
                 "bbbbbb222222: Pulling fs layer", "cccccc333333: Pulling fs layer", "bbbbbb222222: Download complete",
                 "bbbbbb222222: Pull complete", "cccccc333333: Pull complete"]
        with open(log, "a", encoding="utf-8") as f:
            for line in lines:
                f.write(line + "\n")
                if seen:
                    seen(line)
        if image == self.pull_fails:
            return 1
        self.images[image] = 10**9
        return 0

PAGE = """<?xml version="1.0" encoding="UTF-8"?>
<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2013-07-15">
 <Page imageFilename="000001.jpg" imageWidth="1000" imageHeight="800">
  <TextRegion id="r1">
   <TextLine id="l1"><Coords points="10,10 500,10 500,40 10,40"/><Baseline points="10,35 500,35"/>
    <TextEquiv conf="0.91"><Unicode>Jan Haijes tot Sexbierum</Unicode></TextEquiv></TextLine>
   <TextLine id="l2"><Coords points="10,50 500,50 500,80 10,80"/>
    <TextEquiv conf="0.45"><Unicode>ende Aeffke Claeses</Unicode></TextEquiv></TextLine>
   <TextLine id="l3"><Coords points="10,90 500,90 500,120 10,120"/>
    <TextEquiv conf="0.1"><Unicode>BBrongersmallsce</Unicode></TextEquiv></TextLine>
  </TextRegion>
 </Page>
</PcGts>
"""


def build_collection(root: Path):
    for vol, done in (("0001", True), ("0002", False)):
        v = root / vol
        (v / "page").mkdir(parents=True)
        (v / "txt").mkdir()
        (v / "000001.jpg").write_bytes(b"\xff\xd8fakejpg")
        (v / "000002.jpg").write_bytes(b"\xff\xd8fakejpg")
        if done:
            (v / "page" / "000001.xml").write_text(PAGE, encoding="utf-8")
            (v / "txt" / "000001.txt").write_text("Jan Haijes tot Sexbierum\nende Aeffke Claeses\nBBrongersmallsce\n", encoding="utf-8")
            (v / "txt" / "000002.txt").write_text("welke voorschreven is\n", encoding="utf-8")
            (v / "txt" / ".done").touch()
    (root / "batch.log").write_text(
        "20-11 10:00 inv 0001 start (2 scans)\n20-11 10:40 inv 0001 done, 2 txt\n20-11 10:40 0002 start (2 scans)\n",
        encoding="utf-8")
    (root / "hits_0001.md").write_text(
        "| boek | scan | regel | doel | context |\n|---|---|---|---|---|\n| 1 | 000001 | 1 | Haijes (any) | Jan Haijes tot Sexbierum |\n",
        encoding="utf-8")


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(TMP.name) / "proef"
        build_collection(cls.root)
        cfg = Path(TMP.name) / "settings" / "collections.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps({"collections": [{
            "id": "proef", "title": "Proef", "description": "", "years": "1600", "root": str(cls.root),
            "log": str(cls.root / "batch.log"), "hits": [str(cls.root)]}]}), encoding="utf-8")
        cls.engine = FakeEngine()
        server.init(cfg, cls.engine)
        models = Path(TMP.name) / "models"
        for m in ("m1", "m2"):
            (models / m).mkdir(parents=True)
            (models / m / "config.json").write_text("{}")
            (models / m / "charlist.txt").write_text("abc")
            (models / m / "model.keras").write_text("x")
        (models / "no_config").mkdir()
        (models / "baseline2").mkdir()
        (models / "baseline2" / "config.yaml").write_text("x")
        (models / "baseline2" / "model_best_mIoU.pth").write_text("x")
        cls.models = models
        cls.cfg = cfg
        cls.srv = server.make_server(0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def call(self, path, method="GET", body=None, headers=None):
        h = {"Content-Type": "application/json"} if body is not None else {}
        h.update(headers or {})
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, headers=h,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    # ---- pure functions
    def test_norm(self):
        self.assertEqual(server.norm("Haijes"), server.norm("Hayes"))
        self.assertEqual(server.norm("Eelck"), "elk")
        self.assertEqual(server.norm("Claeses,"), "clases")

    def test_lev(self):
        self.assertTrue(server.lev_le("sybrant", "isbrant", 2))
        self.assertFalse(server.lev_le("sybrant", "hendrik", 2))

    def test_conf_label(self):
        self.assertEqual(server.conf_label(0.9), "sure")
        self.assertEqual(server.conf_label(0.5), "unsure")
        self.assertEqual(server.conf_label(0.2), "very unsure")
        self.assertIsNone(server.conf_label(None))

    def test_slug(self):
        self.assertEqual(server.slug("Het Bildt (Tresoar 13-07)"), "het-bildt-tresoar-13-07")

    def test_log_formats(self):
        for line, vol in (("20-11 13:38 weesboek_I2 start (282 scans)", "weesboek_I2"),
                          ("16-11 01:24 inv 0090 done, 370 txt", "0090"),
                          ("12:21 inv 85 start (369 scans)", "85"),
                          ("14:16 inv 85 done, 134 hits", "85")):
            self.assertEqual(server.LOG_RE.match(line).group(3), vol)
        self.assertEqual(server.match_volume("85", ["0085", "0086"]), "0085")

    # ---- API
    def test_volumes_and_status(self):
        code, vols = self.call("/api/volumes?c=proef")
        self.assertEqual(code, 200)
        self.assertEqual([(v["name"], v["state"]) for v in vols], [("0001", "done"), ("0002", "running")])
        code, st = self.call("/api/status")
        s = st["proef"]
        self.assertEqual((s["scans"], s["scans_done"], s["volumes_done"]), (4, 2, 1))
        self.assertEqual(s["running"]["vol"], "0002")

    def test_page_with_certainty(self):
        code, page = self.call("/api/page?c=proef&v=0001&s=000001")
        self.assertEqual(code, 200)
        self.assertEqual([l["n"] for l in page["lines"]], [1, 2, 3])
        self.assertEqual([l["sure"] for l in page["lines"]], ["sure", "unsure", "very unsure"])
        self.assertEqual(page["width"], 1000)

    def test_search_modes(self):
        _, r = self.call("/api/search?c=proef&q=hayes&mode=loose")
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["results"][0]["scan"], "000001")
        _, r = self.call("/api/search?c=proef&q=Haijos&mode=fuzzy")
        self.assertEqual(r["total"], 1)
        _, r = self.call("/api/search?c=proef&q=haijes%20aeffke&mode=loose&w=2")
        self.assertEqual(r["total"], 1)
        code, r = self.call("/api/search?c=proef&q=(&mode=regex")
        self.assertEqual(code, 400)
        # names in old spellings: a patronymic in another form, c for k, a reading error; the words that hit are given
        _, r = self.call("/api/search?c=proef&q=Aefke%20Klaesen&mode=names")
        self.assertEqual((r["total"], r["results"][0]["n"], r["results"][0]["m"]), (1, 2, ["afke", "clases"]))
        self.assertEqual(self.call("/api/search?c=proef&q=Hayes&mode=names")[1]["total"], 1)
        self.assertEqual(self.call("/api/search?c=proef&q=Jan%20Pieters&mode=names")[1]["total"], 0)
        self.assertEqual(self.call("/api/search?c=proef&q=%2C&mode=names")[1]["total"], 0)
        self.assertNotIn("index", self.call("/api/search?c=proef&q=hayes&mode=exact")[1])
        self.assertIsNone(self.call("/api/search?c=proef&q=hayes&mode=names")[1]["index"])       # no index for this collection

    def test_hits(self):
        _, rows = self.call("/api/hits?c=proef&src=old")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["vol"], "0001")

    def test_image_and_traversal(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/img/proef/0001/000001.jpg") as r:
            self.assertEqual(r.headers["Content-Type"], "image/jpeg")
        self.assertEqual(self.call("/api/scans?c=proef&v=..")[0], 400)
        self.assertEqual(self.call("/api/page?c=proef&v=0001&s=..%2Fx")[0], 400)
        self.assertEqual(self.call("/api/volumes?c=bestaatniet")[0], 400)

    def test_local_only(self):
        self.assertEqual(self.call("/api/collections", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.call("/api/collections", "POST", {"title": "x", "root": str(self.root)},
                                   headers={"Origin": "https://evil.example"})[0], 403)

    def test_collections_crud_keeps_files(self):
        code, c = self.call("/api/collections", "POST", {"title": "Tweede proef", "root": str(self.root), "years": "1627"})
        self.assertEqual(code, 201)
        self.assertEqual(c["id"], "tweede-proef")
        code, c2 = self.call("/api/collections", "POST", {"title": "Tweede proef", "root": str(self.root)})
        self.assertEqual(c2["id"], "tweede-proef-2")
        code, err = self.call("/api/collections", "POST", {"title": "Fout", "root": str(self.root / "nee")})
        self.assertEqual(code, 400)
        self.assertIn("does not exist", err["error"])
        code, err = self.call("/api/collections", "POST", {"title": " ", "root": str(self.root)})
        self.assertEqual(code, 400)
        code, c = self.call("/api/collections/tweede-proef", "PUT", {"title": "Hernoemd", "description": "test"})
        self.assertEqual((code, c["title"], c["years"]), (200, "Hernoemd", "1627"))
        saved = json.loads(self.cfg.read_text(encoding="utf-8"))["collections"]
        self.assertIn("Hernoemd", [x["title"] for x in saved])
        for cid in ("tweede-proef", "tweede-proef-2"):
            self.assertEqual(self.call(f"/api/collections/{cid}", "DELETE")[0], 200)
        self.assertEqual([x["id"] for x in self.call("/api/collections")[1]], ["proef"])
        self.assertTrue((self.root / "0001" / "000001.jpg").exists())  # removing from the list deletes nothing

    def test_name_search(self):
        import names
        self.assertEqual(names.fold("claeses"), names.fold("klaeses"))
        self.assertEqual((names.max_edits("elk"), names.max_edits("sybrant"), names.max_edits("rollingswier")), (0, 1, 2))
        N = server.NAMES
        code, n1 = self.call("/api/names", "POST", {"label": "Jan Haijes", "variants": "Jan Hayes; Jan Haies", "mode": "fuzzy"})
        self.assertEqual(code, 201)
        self.assertEqual(n1["variants"], ["Jan Hayes", "Jan Haies"])
        _, n2 = self.call("/api/names", "POST", {"label": "Eelck", "mode": "fuzzy"})
        _, n3 = self.call("/api/names", "POST", {"label": "Aeffke Klaeses", "mode": "exact"})
        _, n4 = self.call("/api/names", "POST", {"label": "Brongersmallste", "mode": "fuzzy"})
        _, n5 = self.call("/api/names", "POST", {"label": "Sexbierum ende", "mode": "fuzzy", "collections": ["proef"]})
        self.assertEqual(self.call("/api/names", "POST", {"label": "  "})[0], 400)
        self.assertEqual(self.call("/api/names", "POST", {"label": "x", "mode": "raar"})[0], 400)
        N.wake.clear()
        self.assertEqual(N.run("proef"), 1)   # one volume has text
        self.assertEqual(self.call("/api/hits?c=proef")[0], 400)     # all hits at once is no longer possible
        rows = {r["label"]: r for r in self.call("/api/hits?c=proef&v=0001&strength=all")[1]["rows"]}
        self.assertEqual((rows["Jan Haijes"]["n"], rows["Jan Haijes"]["kind"], rows["Jan Haijes"]["strong"]), (1, "exact", True))
        self.assertNotIn("Eelck", rows)                      # 'welke' is not Eelck
        self.assertEqual(rows["Aeffke Klaeses"]["sure"], "unsure")   # c = k, exact spelling: strong although unsure
        self.assertTrue(rows["Aeffke Klaeses"]["strong"])
        weak = rows["Brongersmallste"]                       # looks like it, on a very unsure line
        self.assertEqual((weak["kind"], weak["sure"], weak["strong"]), ("similar", "very unsure", False))
        self.assertEqual(rows["Sexbierum ende"]["n"], 1)     # name that runs on into the next line
        self.assertEqual(N.run("proef"), 0)                  # nothing new: nothing searched again
        counts = {n["label"]: n["hits"] for n in self.call("/api/names?c=proef")[1]["names"]}
        self.assertEqual(counts["Jan Haijes"], 1)
        self.assertEqual(self.call(f"/api/names/{n1['id']}", "PUT", {"mode": "exact"})[1]["mode"], "exact")
        for n in (n1, n2, n3, n4, n5):
            self.assertEqual(self.call(f"/api/names/{n['id']}", "DELETE")[0], 200)
        self.assertEqual(self.call("/api/hits?c=proef&v=0001&strength=all")[1]["rows"], [])
        self.assertEqual(len(self.call("/api/hits?c=proef&src=old")[1]), 1)
        N.wake.clear()

    def test_spellings(self):
        import names
        key = server.NAMES._key
        forms = names.spellings("Pieter Hayes", key=key)
        for f in ("pieter hayes", "pyter hayes", "pieter hayesen", "pieter hayesdr"):
            self.assertIn(f, forms)
        self.assertEqual(names.spellings("Pieter _____", key=key), [])          # only a first name
        self.assertEqual(names.clean_name("Aaltje Boyen Abesdr. _____"), "Aaltje Boyen Abesdr")
        self.assertEqual(names.clean_name("Symen Arjens S.L.M."), "Symen Arjens")
        self.assertEqual(names.split_person("Tziedske Walings van der Mey"), ("Tziedske", ["Walings"], "van der Mey"))
        self.assertEqual(names.split_person("x", "Aafje Pieters", "Mug"), ("Aafje", ["Pieters"], "Mug"))
        forms = names.spellings("Aafje Pieters Mug", key=key)
        self.assertEqual(forms[:2], ["aafje pieters", "aafje mug"])
        self.assertIn("lolckie eiwes", names.spellings("Lolck Eves", "F", key=key))   # short words: other vowels, v or w
        self.assertNotIn("janie jans", names.spellings("Jan Jans", "M", key=key))
        self.assertIn("trijn jans", names.spellings("Trijntje Jans", "F", key=key))
        self.assertNotIn("willem jans", names.spellings("Willemtje Jans", "F", key=key))      # a woman is not searched as a man
        self.assertNotIn("wopk jans", names.spellings("Wopkje Jans", "F", key=key, avoid={"wopk"}))
        self.assertIn("haye sybrens", names.spellings("Haye Sybrandts", key=key))
        self.assertIn("durk krelis", names.spellings("Dirk Cornelis", key=key))
        self.assertIn("andries lyuwes", names.spellings("Andries Lieuwes", key=key))
        self.assertLessEqual(len(names.spellings("Trijntje Dirks de Jong", "F", key=key)), names.MAX_VARIANTS)
        # the mask for words with two reading errors never rejects a word that is within two errors
        for a, b in (("rollingswier", "rolingswir"), ("wassenaar", "wasenaer"), ("sybrandts", "sijbrants")):
            a, b = names.fold(server.norm(a)), names.fold(server.norm(b))
            if server.lev_le(a, b, 2):
                self.assertLessEqual((names._pairs_mask(a) ^ names._pairs_mask(b)).bit_count(), 8)
        self.assertEqual([x["name"] for x in names.people_from_text("Jan Hayes;Jan_(1)\n\nPiet Jans\n")], ["Jan Hayes", "Piet Jans"])
        self.assertEqual(names.people_from_text('[{"name": "Jan Hayes", "uid": "u"}]')[0]["uid"], "u")

    def test_possible_reading_errors(self):
        """One word of a name as a typical reading error: kept apart from the usual hits."""
        import names
        N = server.NAMES
        self.assertIsNotNone(N.prices)                                           # reading_errors.json is there
        price = N.prices.price
        self.assertLess(price("sub", "n", "u", ""), 0.6)                         # u for n: Loghi does that
        self.assertGreater(price("del", "y", "", ""), 1.3)                       # a dropped y is chance
        self.assertEqual((names.Prices.budget(3), names.Prices.budget(4) > 1, names.Prices.budget(12) > 3), (0, True, True))
        self.assertIsNotNone(names.weighted("hendriks", "heudryks", price, 2.5))
        self.assertIsNone(names.weighted("pyters", "ptrs", price, 2.0))
        raw = ["compareerde Jan Heudryks ende", "Trijn Jaus zijn wijff", "item Jau Heudryks voornoemt", "ende Jan Hedrs mede",
               "Pieter Jaus Monsma", "Pieter Jans Mousna", "noch Jan Hendriks"]
        words = {w for line in raw for w in server.norm(line).split()}
        tokfold = {w: names.fold(w) for w in words}
        folds = set(tokfold.values())
        voc = {"stamp": 0, "tokfold": tokfold, "folds": folds, "alphabet": "".join(sorted(set("".join(folds)))), "by_len": None, "cand": {}}
        people = [{"id": "a", "label": "Jan Hendriks", "variants": [], "mode": "fuzzy", "relatives": ["Trijn Jans"]},
                  {"id": "b", "label": "Trijn Jans", "variants": [], "mode": "fuzzy"},
                  {"id": "c", "label": "Jan Hendriks", "variants": [], "mode": "exact"},
                  {"id": "d", "label": "Pieter Jans Monsma", "variants": [], "mode": "fuzzy"}]
        page = [("000009", raw, [server.norm(x) for x in raw])]
        rows, cut = N._search_volume("proef", "0001", page, people, N._compile(people, voc), voc)
        got = {k: [r[1:3] for r in v] for k, v in rows.items()}
        # Heudryks for Hendriks (u for n, y for i) and Jaus for Jans: possible reading errors. Two words read
        # wrong (Jau Heudryks) or letters missing (Hedrs): nothing.
        self.assertEqual(got["a"], [[1, names.LOOSE], [7, names.EXACT]])
        self.assertEqual(got["b"], [[2, names.LOOSE]])
        self.assertEqual(got["c"], [[7, names.EXACT]])                           # exact spelling only: no reading errors
        self.assertEqual(got["d"], [[5, names.LOOSE], [6, names.LOOSE]])         # the second or the third word of a name
        self.assertEqual([r[4] for r in rows["a"]], [[], []])                    # a relative only supports with a usual hit
        self.assertEqual(cut, {})
        self.assertFalse(N._strong(rows["a"][0]))
        keep = N.prices
        try:
            N.prices = None                                                      # without the file: the usual hits only
            rows, _ = N._search_volume("proef", "0001", page, people, N._compile(people, voc), voc)
            self.assertEqual({k: [r[1:3] for r in v] for k, v in rows.items()}, {"a": [[7, names.EXACT]], "c": [[7, names.EXACT]]})
        finally:
            N.prices = keep
        # through the server: only shown when asked for, and counted apart
        extra = self.root / "0001" / "txt" / "000003.txt"
        extra.write_text("compareerde Jan Heudryks ende\nnoch Jan Hendriks\n", encoding="utf-8")
        try:
            _, n = self.call("/api/names", "POST", {"label": "Jan Hendriks", "mode": "fuzzy"})
            server.index_for("proef").checked = 0
            N.wake.clear()
            N.run("proef")
            usual = self.call(f"/api/hits?c=proef&id={n['id']}&strength=all")[1]["rows"]
            self.assertEqual([(r["scan"], r["n"], r["kind"]) for r in usual], [("000003", 2, "exact")])
            loose = self.call(f"/api/hits?c=proef&id={n['id']}&strength=loose")[1]["rows"]
            self.assertEqual([(r["scan"], r["n"], r["kind"], r["strong"]) for r in loose], [("000003", 1, "loose", False)])
            self.assertEqual(self.call(f"/api/hits?c=proef&id={n['id']}&strength=loose_supported")[1]["count"], 0)
            person = next(x for x in self.call("/api/hits/summary?c=proef&strength=all")[1]["people"] if x["id"] == n["id"])
            self.assertEqual((person["total"], person["loose"], person["shown"]), (1, 1, 1))
            person = next(x for x in self.call("/api/hits/summary?c=proef&strength=loose")[1]["people"] if x["id"] == n["id"])
            self.assertEqual(person["shown"], 1)
            self.assertEqual({x["label"]: x["hits"] for x in self.call("/api/names?c=proef")[1]["names"]}["Jan Hendriks"], 1)
            marks = [m for m in self.call("/api/hits/marks?c=proef&v=0001")[1] if m["id"] == n["id"]]
            self.assertEqual([(m["scan"], m["n"]) for m in marks], [("000003", 2)])   # no tags in View for reading errors
            self.assertEqual(self.call(f"/api/names/{n['id']}", "DELETE")[0], 200)
        finally:
            extra.unlink()
            server.index_for("proef").checked = 0
            N.wake.clear()
            N.run("proef")
            N.wake.clear()

    def test_split_word(self):
        """A name that Loghi read as two words (Sij brensz), also over the end of a line."""
        N = server.NAMES
        raw = ["vtekent haije Sij brensz ende", "Pieter Hay", "es voornoemt"]
        words = {w for line in raw for w in server.norm(line).split()}
        import names
        tokfold = {w: names.fold(w) for w in words}
        folds = set(tokfold.values())
        voc = {"stamp": 0, "tokfold": tokfold, "folds": folds, "alphabet": "".join(sorted(set("".join(folds)))), "by_len": None, "cand": {}}
        people = [{"id": "a", "label": "Haije Sijbrens", "variants": [], "mode": "fuzzy"},
                  {"id": "b", "label": "Pieter Hayes", "variants": [], "mode": "fuzzy"}]
        rows, cut = N._search_volume("proef", "0001", [("000009", raw, [server.norm(x) for x in raw])], people, N._compile(people, voc), voc)
        self.assertEqual({k: [r[:3] for r in v] for k, v in rows.items()}, {"a": [["000009", 1, 0]], "b": [["000009", 2, 0]]})
        self.assertEqual(cut, {})

    def test_name_lists_import_export(self):
        N = server.NAMES
        self.assertEqual([l["id"] for l in self.call("/api/names")[1]["lists"]], ["mine"])
        people = [{"name": "Jan Hayes", "uid": "Jan_Hayes_(1)", "sex": "M", "relatives": ["Aeffke Claeses", "Eelke _____"], "year": 1650},
                  {"name": "Jan Hayes", "uid": "Jan_Hayes_(2)", "year": 1611},
                  {"name": "Aeffke Claeses Mug", "given": "Aeffke Claeses", "surname": "Mug", "sex": "F", "relatives": ["Jan Hayes"]},
                  {"name": "Pieter _____", "uid": "Pieter_(9)"}]
        body = {"title": "Tree", "link": "https://example.org/wiki/{uid}", "collections": ["proef"], "people": people}
        self.assertEqual(self.call("/api/names/import", "POST", dict(body, link="ftp://x"))[0], 400)
        self.assertEqual(self.call("/api/names/import", "POST", dict(body, people=[]))[0], 400)
        code, r = self.call("/api/names/import", "POST", body)
        self.assertEqual((code, r["added"], r["merged"], [s["name"] for s in r["skipped"]]), (201, 2, 1, ["Pieter _____"]))
        lid = r["list"]["id"]
        self.assertEqual(self.call("/api/names/import", "POST", body)[0], 400)      # a list with this name exists
        got = self.call(f"/api/names?c=proef&list={lid}")[1]
        self.assertEqual({l["title"]: l["names"] for l in got["lists"]}, {"My names": 0, "Tree": 2})
        jan = next(n for n in got["names"] if n["label"] == "Jan Hayes")
        self.assertEqual((jan["refs"], jan["relatives"], jan["year"], jan["list"]), (["Jan_Hayes_(1)", "Jan_Hayes_(2)"], ["Aeffke Claeses"], 1611, lid))
        N.wake.clear()
        self.assertEqual(N.run("proef"), 1)
        s = self.call("/api/hits/summary?c=proef&strength=supported")[1]
        self.assertEqual((s["count"], s["hits"], s["names"]), (2, 2, 2))
        p = next(x for x in s["people"] if x["label"] == "Jan Hayes")
        self.assertEqual((p["shown"], p["supported"], p["books"], p["links"][1]), (1, 1, 1, "https://example.org/wiki/Jan_Hayes_(2)"))
        rows = self.call(f"/api/hits?c=proef&id={p['id']}&strength=supported")[1]
        self.assertEqual((rows["count"], rows["rows"][0]["relatives"], rows["rows"][0]["text"], rows["rows"][0]["after"]),
                         (1, ["Aeffke Claeses"], "Jan Haijes tot Sexbierum", "ende Aeffke Claeses"))
        self.assertEqual([m["label"] for m in self.call("/api/hits/marks?c=proef&v=0001")[1]], ["Jan Hayes", "Aeffke Claeses Mug"])
        self.assertEqual(self.call("/api/hits/summary?c=proef&q=aeff&sort=hits")[1]["count"], 1)
        self.assertEqual(self.call("/api/hits/summary?c=proef&strength=raar")[0], 400)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/hits/export?c=proef&strength=all") as resp:
            self.assertIn("text/csv", resp.headers["Content-Type"])
            lines = resp.read().decode("utf-8").splitlines()
        self.assertTrue(lines[0].startswith("person,uid,link,list,book,scan,line,strength,spelling,certainty"))
        row = next(l for l in lines if l.startswith("Jan Hayes,"))
        for part in ("Jan_Hayes_(1) | Jan_Hayes_(2)", "https://example.org/wiki/Jan_Hayes_(1)", ",Tree,0001,000001,1,strong,exact,", "Aeffke Claeses", "Jan Haijes tot Sexbierum"):
            self.assertIn(part, row)
        # a new name: only that name is searched again, the other hits stay
        seen = []
        compile_ = N._compile
        N._compile = lambda people, voc: seen.append([x["label"] for x in people]) or compile_(people, voc)
        try:
            _, extra = self.call("/api/names", "POST", {"label": "Sexbierum", "list": "mine", "relatives": "Jan Haijes"})
            N.wake.clear()
            self.assertEqual(N.run("proef"), 1)
            self.assertEqual(seen, [["Sexbierum"]])
            self.assertEqual(N.run("proef"), 0)
        finally:
            N._compile = compile_
        self.assertEqual(self.call("/api/hits/summary?c=proef&strength=all")[1]["count"], 3)
        self.assertEqual(self.call(f"/api/hits?c=proef&id={extra['id']}&strength=supported")[1]["count"], 1)
        # a list that is switched off: hits hidden at once, nothing is searched again
        self.assertEqual(self.call(f"/api/lists/{lid}", "PUT", {"on": False})[1]["on"], False)
        self.assertEqual(self.call("/api/hits/summary?c=proef&strength=all")[1]["count"], 1)
        self.assertEqual(self.call(f"/api/hits/summary?c=proef&strength=all&list={lid}")[1]["count"], 2)   # asked for by name
        self.assertEqual(self.call("/api/hits/marks?c=proef&v=0001")[1][0]["label"], "Sexbierum")
        self.assertFalse(N.wake.is_set())
        self.assertEqual(N.run("proef"), 0)
        self.assertEqual(self.call(f"/api/lists/{lid}", "PUT", {"title": "My names"})[0], 400)
        self.assertEqual(self.call(f"/api/lists/{lid}", "PUT", {"title": "Family tree", "on": True})[1]["title"], "Family tree")
        self.assertEqual(self.call("/api/lists", "POST", {"title": " "})[0], 400)
        code, empty = self.call("/api/lists", "POST", {"title": "Empty"})
        self.assertEqual((code, empty["on"]), (201, True))
        # import into an existing list from pasted lines
        code, r = self.call("/api/names/import", "POST", {"list": empty["id"], "text": "Aeffke Claeses;ref 1\nJan\n"})
        self.assertEqual((r["added"], len(r["skipped"])), (1, 1))
        saved = json.loads((Path(TMP.name) / "settings" / "names.json").read_text(encoding="utf-8"))
        self.assertEqual([l["title"] for l in saved["lists"]], ["My names", "Family tree", "Empty"])
        self.assertEqual(self.call("/api/lists/mine", "DELETE")[0], 400)
        self.assertEqual(self.call(f"/api/lists/{lid}", "DELETE")[1]["removed"], 2)
        self.assertEqual(self.call(f"/api/lists/{empty['id']}", "DELETE")[1]["removed"], 1)
        self.assertEqual(self.call(f"/api/names/{extra['id']}", "DELETE")[0], 200)
        self.assertEqual(self.call("/api/names")[1]["names"], [])
        N.wake.clear()
        N.run("proef")
        self.assertEqual(self.call("/api/hits/summary?c=proef&strength=all")[1]["hits"], 0)

    def test_add_book_with_the_text_of_an_earlier_reading(self):      # after pull request 3 of sakewagenaar
        import shutil
        B, src, dest = server.BOOKS, Path(TMP.name) / "bron_met_page", self.root / "met_tekst"
        B.min_free_gb = 0
        (src / "page").mkdir(parents=True)
        for n in ("scan (1)", "000002", "000003", "000004", "000005"):
            (src / f"{n}.jpg").write_bytes(b"\xff\xd8" + bytes(2000))
        (src / "page" / "scan (1).xml").write_text(page_xml("scan (1)", "Eerste regel"), encoding="utf-8")
        (src / "page" / "000002.XML").write_text(page_xml("000002", "Tweede regel"), encoding="utf-8")
        (src / "page" / "000003.xml").write_text(page_xml("000003"), encoding="utf-8")             # lines, but never read
        (src / "page" / "000004.xml").write_text("<alto><Page/></alto>", encoding="utf-8")         # no PageXML
        body = {"collection": "proef", "kind": "folder", "book": "met_tekst", "path": str(src)}
        def add(**extra):
            code, job = self.call("/api/books", "POST", dict(body, **extra))
            self.assertEqual(code, 201)
            B.run_pending()
            return self.call("/api/jobs")[1][0]
        def clear():
            shutil.rmtree(dest, ignore_errors=True)
            server._vol_cache.clear()
            server._indexes.pop("proef", None)
        try:
            add()                                                       # not asked for: only the scans
            self.assertFalse((dest / "page").exists() or (dest / "txt").exists())
            clear()
            job = add(import_page=True)
            self.assertEqual(job["state"], "done")
            for part in ("5 scans copied.", "2 scans got the text of an earlier reading.", "For 2 scans the folder page has a file",
                         "The other scans still have to be read."):
                self.assertIn(part, job["message"])
            self.assertEqual({f.name: f.read_text(encoding="utf-8") for f in (dest / "txt").glob("*")},
                             {"scan_1.txt": "Eerste regel\n", "000002.txt": "Tweede regel\n"})
            self.assertEqual(sorted(f.name for f in (dest / "page").glob("*")), ["000002.xml", "scan_1.xml"])
            marker = readqueue.read_marker(dest)
            self.assertEqual(sorted(marker["imported"]), ["000002", "scan_1"])
            self.assertNotIn("models", marker)                          # nobody knows which model read it
            self.assertEqual(readqueue.scan_state(dest)["todo"], ["000003", "000004", "000005"])
            self.assertEqual(self.call("/api/search?c=proef&q=Tweede&mode=loose")[1]["total"], 1)
            # broken off and added again: what has text here by now stays as it is
            (dest / "txt" / "000002.txt").write_text("Beter gelezen\n", encoding="utf-8")
            (dest / "page" / "000002.xml").write_text(page_xml("000002", "Beter gelezen"), encoding="utf-8")
            (dest / "txt" / "scan_1.txt").unlink()
            (dest / "page" / "scan_1.xml").write_text(page_xml("scan_1", "Al hier"), encoding="utf-8")
            B.jobs[-1]["state"] = "stopped"
            self.assertIn("1 scan got the text", add(import_page=True)["message"])
            self.assertEqual((dest / "txt" / "000002.txt").read_text(encoding="utf-8"), "Beter gelezen\n")
            self.assertEqual((dest / "txt" / "scan_1.txt").read_text(encoding="utf-8"), "Al hier\n")
            self.assertIn("Beter gelezen", (dest / "page" / "000002.xml").read_text(encoding="utf-8"))
            clear()
            # with a reading model only the scans without text go into the queue; a book with all its text does not
            job = add(import_page=True, read_model=self.queue_setup().models()[0])
            self.assertIn("now in the reading queue", job["message"])
            item = next(i for i in self.call("/api/queue")[1]["items"] if i["book"] == "met_tekst")
            self.assertEqual(item["total"], 3)
            self.call(f"/api/queue/{item['id']}", "DELETE")
            clear()
            for n in ("000003", "000004", "000005"):
                (src / "page" / f"{n}.xml").write_text(page_xml(n, "Nog een regel"), encoding="utf-8")
            server.NAMES.wake.clear()
            job = add(import_page=True, read_model="m1")
            self.assertIn("All scans of the book have text now (state: done).", job["message"])
            self.assertNotIn("queue", job["message"])
            self.assertTrue(server.NAMES.wake.is_set())                 # the name finder looks at the new text
            v = next(v for v in self.call("/api/volumes?c=proef")[1] if v["name"] == "met_tekst")
            self.assertEqual((v["state"], v["txt"]), ("done", 5))
            clear()
            shutil.rmtree(src / "page")
            self.assertIn("There was no text to take over. The book is now in the list with the state to do.", add(import_page=True)["message"])
        finally:
            clear()
            shutil.rmtree(src, ignore_errors=True)
            server.NAMES.wake.clear()

    def test_take_over_text_of_a_book_that_is_in_the_collection(self):
        B, book = server.BOOKS, self.make_book("elders", 3)
        self.addCleanup(self.drop_book, "elders")
        listed = lambda: next((b for b in self.call("/api/books/text?c=proef")[1] if b["name"] == "elders"), None)
        ask = lambda: self.call("/api/books", "POST", {"collection": "proef", "kind": "text", "book": "elders"})
        self.assertIsNone(listed())
        self.assertEqual(ask()[0], 400)                                 # nothing to take over
        (book / "page").mkdir()
        first = page_xml("000001", "Gelezen buiten dit programma")
        (book / "page" / "000001.xml").write_text(first, encoding="utf-8")
        (book / "page" / "000002.xml").write_text(page_xml("000002"), encoding="utf-8")
        (book / "page" / "999999.xml").write_text(page_xml("999999", "Zonder scan"), encoding="utf-8")
        self.assertEqual((listed()["pages"], listed()["scans"]), (2, 3))
        self.assertEqual(ask()[0], 201)
        self.assertIsNone(listed())                                     # on the list of jobs already
        self.assertEqual(ask()[0], 400)
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        self.assertEqual((job["state"], job["kind"]), ("done", "text"))
        self.assertIn("1 scan got the text of an earlier reading. For 1 scan the folder page has a file", job["message"])
        self.assertEqual([f.name for f in (book / "txt").glob("*")], ["000001.txt"])
        self.assertEqual((book / "page" / "000001.xml").read_text(encoding="utf-8"), first)
        self.assertIsNone(listed())                                     # the file without text is not offered again ...
        (book / "page" / "000002.xml").write_text(page_xml("000002", "Nu wel"), encoding="utf-8")
        os.utime(book / "page" / "000002.xml", (1, 1))
        self.assertEqual(listed()["pages"], 1)                          # ... until it changes
        (book / "page" / "000003.xml").write_text(page_xml("000003", lines=False), encoding="utf-8")     # an empty page
        ask()
        B.run_pending()
        self.assertIn("state: done", self.call("/api/jobs")[1][0]["message"])
        self.assertTrue((book / "txt" / ".done").exists())
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "text", "book": "../x"})[0], 400)
        self.assertIn(self.call("/api/books", "POST", {"collection": "proef", "kind": "text", "book": "bestaat_niet"})[0], (400, 404))

    def test_take_over_only_pages_that_were_read(self):
        B, book = server.BOOKS, self.make_book("gemengd", 7)
        self.addCleanup(self.drop_book, "gemengd")
        page = book / "page"
        page.mkdir()
        def put(n, xml):
            (page / f"{n:06d}.xml").write_text(xml, encoding="utf-8")
        def take():
            self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "text", "book": "gemengd"})[0], 201)
            B.run_pending()
            return self.call("/api/jobs")[1][0]
        # a reading by Loghi that broke off after the first step: a file without lines for every scan
        for n in range(1, 8):
            put(n, page_xml(n, lines=False))
        job = take()
        self.assertEqual(job["state"], "done")
        self.assertIn("There was no text to take over. For 7 scans the folder page has a file", job["message"])
        self.assertEqual(list((book / "txt").glob("*")), [])
        self.assertEqual(len(readqueue.scan_state(book)["todo"]), 7)
        # finished: one page with an encoding nobody knows does not stop the others, and only the page without lines
        # that Loghi itself looked at is an empty page
        eq = "<TextEquiv><Unicode>12 gulden</Unicode></TextEquiv>"
        cell = f'<TableRegion id="t"><TableCell id="c"><TextLine id="l9">{eq}</TextLine></TableCell></TableRegion></Page>'
        put(1, page_xml(1, "x").replace("UTF-8", "x-onbekend", 1))
        put(2, page_xml(2, lines=False))
        put(3, page_xml(3, lines=False, maker="Transkribus"))                       # never transcribed
        put(4, page_xml(4, lines=False).replace("</Page>", cell))                   # text in a table only
        put(5, page_xml(5, "Kop boven de tabel").replace("</Page>", cell))          # part of the text in a table
        put(6, page_xml(6, lines=False).replace("</Page>", f'<TextRegion id="r">{eq}</TextRegion></Page>'))
        put(7, page_xml(7, "Gewone regel"))
        for n in range(1, 8):
            os.utime(page / f"{n:06d}.xml", (n, n))
        job = take()
        self.assertIn("2 scans got the text of an earlier reading. On 1 of them Loghi found no lines. "
                      "For 5 scans the folder page has a file", job["message"])
        self.assertEqual({f.name: f.read_text(encoding="utf-8") for f in (book / "txt").glob("*")},
                         {"000002.txt": "\n", "000007.txt": "Gewone regel\n"})
        self.assertEqual(readqueue.scan_state(book)["todo"], ["000001", "000003", "000004", "000005", "000006"])

    def test_queue_and_taking_over_text_do_not_meet(self):
        import shutil
        B, Q, book, src = server.BOOKS, self.queue_setup(), self.make_book("samen", 2), Path(TMP.name) / "bron_samen"
        old, B.min_free_gb = B._min_free, 0
        self.addCleanup(self.drop_book, "samen")
        self.addCleanup(shutil.rmtree, src, True)
        self.addCleanup(setattr, B, "_min_free", old)
        (book / "page").mkdir()
        (book / "page" / "000001.xml").write_text(page_xml("000001", "Al gelezen"), encoding="utf-8")
        put = lambda name="samen": self.call("/api/queue", "POST", {"collection": "proef", "books": [name], "model": "m1"})
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "text", "book": "samen"})[0], 201)
        code, answer = put()                                            # the job still has to begin
        self.assertEqual((code, answer["error"]), (400, "Book samen is already being added."))
        B.run_pending()
        code, answer = put()
        self.assertEqual((code, answer["added"][0]["total"]), (201, 1))
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "text", "book": "samen"})[0], 400)
        self.call(f"/api/queue/{answer['added'][0]['id']}", "DELETE")
        # a folder with text that broke off is not taken up again while the queue has the book
        src.mkdir()
        (src / "000001.jpg").write_bytes(b"\xff\xd8" + bytes(2000))
        body = {"collection": "proef", "kind": "folder", "book": "samen2", "path": str(src), "import_page": True}
        self.addCleanup(self.drop_book, "samen2")
        self.assertEqual(self.call("/api/books", "POST", body)[0], 201)
        B.run_pending()
        B.jobs[-1]["state"] = "stopped"
        qid = put("samen2")[1]["added"][0]["id"]
        code, answer = self.call("/api/books", "POST", body)
        self.assertEqual((code, answer["error"]), (400, "Book samen2 is already in the queue."))
        self.call(f"/api/queue/{qid}", "DELETE")
        for name in ("nog_niet.", "..."):                               # Windows: the book nog_niet, the collection itself
            self.assertEqual(self.call("/api/books", "POST", dict(body, book=name)), (400, {"error": "The name of the book may not end with a dot."}))
        # one folder that cannot be opened does not hide the other books
        (book / "page" / "000002.xml").write_text(page_xml("000002", "Ook gelezen"), encoding="utf-8")
        self.make_book("dicht", 1)
        self.addCleanup(self.drop_book, "dicht")
        real = B._pages_without_text
        def closed(d):
            if d.name == "dicht":
                raise PermissionError("no access")
            return real(d)
        B._pages_without_text = closed
        self.addCleanup(B.__dict__.pop, "_pages_without_text", None)
        self.assertIn("samen", [b["name"] for b in self.call("/api/books/text?c=proef")[1]])

    def test_take_over_the_text_of_all_books(self):
        B, Q = server.BOOKS, self.queue_setup()
        old, B.min_free_gb = B._min_free, 0
        self.addCleanup(setattr, B, "_min_free", old)
        ask = lambda **k: self.call("/api/books", "POST", dict({"collection": "proef", "kind": "text", "all": True}, **k))
        names = lambda: [b["name"] for b in self.call("/api/books/text?c=proef")[1]]
        self.assertEqual(ask(), (400, {"error": "No book of this collection has text to take over."}))
        books = {}
        for name in ("alle1", "alle2", "alle3", "alle4"):
            books[name] = self.make_book(name, 2)
            self.addCleanup(self.drop_book, name)
            (books[name] / "page").mkdir()
            for n in (1, 2):
                (books[name] / "page" / f"{n:06d}.xml").write_text(page_xml(n, f"Regel {n} van {name}"), encoding="utf-8")
        (books["alle1"] / "page" / "000002.xml").write_text(page_xml(2, lines=False), encoding="utf-8")     # an empty page
        (books["alle2"] / "page" / "000002.xml").unlink()                                                  # still to be read
        self.assertEqual(names(), list(books))
        self.assertEqual(self.call("/api/queue", "POST", {"collection": "proef", "books": ["alle4"], "model": "m1"})[0], 201)
        qid = next(i["id"] for i in self.call("/api/queue")[1]["items"] if i["book"] == "alle4" and i["state"] == "waiting")
        code, job = ask(read_model="m1")
        self.assertEqual((code, job["books"], job["total"]), (201, ["alle1", "alle2", "alle3"], 3))         # not the book in the queue
        self.assertEqual(names(), [])
        self.assertEqual(ask()[0], 400)                                 # one job at a time
        for body in ({"kind": "text", "book": "alle2"}, {"kind": "tresoar", "access": "13-07", "inv": 1, "book": "alle2"}):
            self.assertEqual(self.call("/api/books", "POST", dict(body, collection="proef"))[1]["error"], "Book alle2 is already being added.")
        self.assertEqual(self.call("/api/queue", "POST", {"collection": "proef", "books": ["alle3"], "model": "m1"})[0], 400)
        # one book fails; the others are done all the same
        real, seen = B._pages_without_text, {}
        def broken(d):
            if d.name == "alle3":                                       # what was done before is free for the queue again
                seen.update({n: B.takes_text("proef", n) for n in books})
                raise PermissionError("no access")
            return real(d)
        B._pages_without_text = broken
        try:
            B.run_pending()
        finally:
            del B._pages_without_text
        self.assertEqual(seen, {"alle1": False, "alle2": False, "alle3": True, "alle4": False})
        job = self.call("/api/jobs")[1][0]
        self.assertEqual((job["state"], job["message"]), ("done",
            "3 scans got the text of an earlier reading. On 1 of them Loghi found no lines. 1 book has text for all scans now (state: done). "
            "1 book is now in the reading queue. 1 book could not be done. The first is book alle3: no access"))
        self.assertTrue((books["alle1"] / "txt" / ".done").exists())
        self.assertEqual([(i["book"], i["total"]) for i in self.call("/api/queue")[1]["items"] if i["book"] == "alle2"], [("alle2", 1)])
        self.assertEqual(self.call("/api/search?c=proef&q=alle1&mode=loose")[1]["total"], 1)
        for i in self.call("/api/queue")[1]["items"]:
            if i["book"] in ("alle2", "alle4"):
                self.call(f"/api/queue/{i['id']}", "DELETE")
        self.assertEqual(names(), ["alle3", "alle4"])                   # the rest can be asked again
        # stopped after the first book, and after a restart: it goes on with the next one and counts on
        self.assertEqual(ask()[0], 201)
        mine, keep = B.jobs[-1], B.save
        def stop():
            keep()
            B.cancelled.add(mine["id"])
        B.save = stop
        try:
            B.run_pending()
        finally:
            del B.save
        self.assertEqual((mine["state"], mine["at"], names()), ("stopped", 1, ["alle4"]))
        B.cancelled.discard(mine["id"])
        mine["state"] = "running"
        B.save()
        again = type(B)(server, B.file.parent, min_free_gb=0)           # what a new start reads from jobs.json
        again.run_pending()
        self.assertEqual((again.jobs[-1]["state"], again.jobs[-1]["message"]), ("done",
            "4 scans got the text of an earlier reading. 2 books have text for all scans now (state: done)."))
        mine["state"] = "done"
        server._vol_cache.pop("proef", None)
        self.assertEqual(names(), [])

    def test_messages_of_a_job_are_translated_to_the_end(self):
        import shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is not installed")
        html = (Path(server.__file__).parent / "index.html").read_text(encoding="utf-8")
        a, b = html.index("/*I18N*/"), html.index("function trLoose")
        script = html[a:b] + html[b:html.index("\n}\n", b) + 3]
        texts = ["Done: 5 scans copied. 2 got a name without spaces or brackets in the copy; the old names are in x.json in the "
                 "book folder. The original folder was not changed. 5 scans got the text of an earlier reading. On 2 of them "
                 "Loghi found no lines. All scans of the book have text now (state: done).",
                 "Done: 5 scans copied. The original folder was not changed. 3 scans got the text of an earlier reading. "
                 "For 2 scans the folder page has a file, but without text that can be taken over. The other scans still have to be read.",
                 "3 scans got the text of an earlier reading. On 1 of them Loghi found no lines. 12 books have text for all scans now "
                 "(state: done). 1 book is now in the reading queue. 2 books have scans that still have to be read. "
                 "2 books could not be done. The first is book 0003: No space left",
                 "Book 0001: done. 1 scan got the text of an earlier reading. For 1 scan the folder page has a file, but without "
                 "text that can be taken over. The book is now in the reading queue."]
        for lang in ("nl", "fy"):
            code = (f"const store = {{ get: () => '{lang}' }};\n{script}\n"
                    f"console.log(JSON.stringify([LANG].concat({json.dumps(texts)}.map(trLoose))));")
            f = Path(TMP.name) / "vertaal.js"
            f.write_text(code, encoding="utf-8")
            r = subprocess.run([node, str(f)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            used, *out = json.loads(r.stdout)
            self.assertEqual(used, lang)
            for t in out:
                self.assertNotRegex(t, r"\b(the|scans? got|folder|been|have|still|found|done|books?)\b", t)

    def test_reading_models_that_loghi_accepts(self):
        import shutil, subprocess
        Q, extra, far = self.queue_setup(), self.models / "nieuw", Path(TMP.name) / "elders_model"
        extra.mkdir()
        try:
            (extra / "config.json").write_text("{}")
            (extra / "model.keras").write_text("x")
            self.assertEqual((readqueue.model_lacks(extra), Q.models()), ("charlist", ["m1", "m2"]))
            (extra / "tokenizer.json").write_text(json.dumps({"0": "[PAD]", "1": "[UNK]", "2": "a", "3": "ſ"}), encoding="utf-8")
            self.assertEqual((readqueue.model_lacks(extra), Q.models()), (None, ["m1", "m2", "nieuw"]))
            self.assertIn("nieuw", self.call("/api/health?fresh=1")[1]["models"]["reading"])
            Q.data["last_model"] = "nieuw"                              # the warning while correcting knows its characters
            self.assertEqual(server.CORR.charset(), " aſ")
            Q.data["last_model"] = "m1"
            self.assertEqual(server.CORR.charset(), " abc")
            Q.data["last_model"] = "nieuw"
            good = (extra / "tokenizer.json").read_text(encoding="utf-8")
            for other in ('{"version": "1.0", "added_tokens": [], "model": {"vocab": {"a": 0}}}', '["a", "b"]', "{}"):
                (extra / "tokenizer.json").write_text(other, encoding="utf-8")
                self.assertIsNone(server.CORR.charset(), other)         # not the form of Loghi: no warning, and no error
            (extra / "tokenizer.json").write_text(good, encoding="utf-8")
            # a model folder that is a link: its real place is handed to the container
            here = f"{self.models.as_posix()}:/models"
            self.assertEqual(readqueue.model_mount(self.models, "nieuw"), ["-v", here])
            shutil.move(str(extra), str(far))
            if os.name == "nt":
                subprocess.run(["cmd", "/c", "mklink", "/J", str(extra), str(far)], check=True, capture_output=True)
            else:
                os.symlink(far, extra)
            self.assertIn("nieuw", Q.models())
            mount = f"{Path(os.path.realpath(far)).as_posix()}:/models/nieuw"
            self.assertEqual(readqueue.model_mount(self.models, "nieuw"), ["-v", mount])
            steps = {s[1]: s[3] for s in readqueue.pipeline("nieuw", 2, self.models)}
            self.assertEqual([k for k, o in steps.items() if mount in o], ["htr", "merge"])
            self.assertEqual([k for k, o in steps.items() if here in o], ["lines"])
        finally:
            Q.data.pop("last_model", None)
            if far.exists():
                (os.rmdir if os.name == "nt" else os.unlink)(extra)     # the link only
                shutil.rmtree(far)
            else:
                shutil.rmtree(extra)

    def test_add_book_from_folder(self):
        B = server.BOOKS
        B.min_free_gb = 0
        src = Path(TMP.name) / "bron"
        src.mkdir(exist_ok=True)
        for i in (1, 2, 3):
            (src / f"{i:06d}.jpg").write_bytes(b"\xff\xd8" + bytes(2000))
        (src / "notitie.txt").write_text("geen scan")
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "nieuw boek", "path": str(src)})[0], 400)
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "0001", "path": str(src)})[0], 400)
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "leeg", "path": str(self.root / "0001" / "txt")})[0], 400)
        self.assertEqual(self.call("/api/books", "POST", {"collection": "nee", "kind": "folder", "book": "x", "path": str(src)})[0], 400)
        code, job = self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "uit_map", "path": str(src)})
        self.assertEqual((code, job["state"], job["total"]), (201, "waiting", 3))
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "uit_map", "path": str(src)})[0], 400)
        B.run_pending()
        done = self.call("/api/jobs")[1][0]
        self.assertEqual((done["state"], done["done"]), ("done", 3))
        self.assertEqual(sorted(f.name for f in (self.root / "uit_map").iterdir()), ["000001.jpg", "000002.jpg", "000003.jpg"])
        self.assertEqual(len(list(src.iterdir())), 4)           # the source folder is untouched
        vols = {v["name"]: v for v in self.call("/api/volumes?c=proef")[1]}
        self.assertEqual((vols["uit_map"]["scans"], vols["uit_map"]["state"]), (3, "to do"))
        import shutil
        shutil.rmtree(self.root / "uit_map")
        server._vol_cache.clear()

    def test_add_book_from_tresoar(self):
        import books
        B = server.BOOKS
        B.min_free_gb = 0
        online, asked = 11, []

        def fake(url, timeout=120):
            asked.append(url)
            num = url.rsplit("_", 1)[1].split(".")[0]
            scan = int(num)
            if "_0077%2F" not in url or len(num) != 5:   # this finding aid numbers its scans with 5 digits
                return False
            return (b"\xff\xd8" + bytes(1500)) if scan <= online else False

        B.fetch = fake
        self.assertIn("13-07_0090_000012.jp2", books.tresoar_url("13-07", 90, 12, 2000).replace("%2F", "/"))
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "tresoar", "access": "dertien", "inv": 77})[0], 400)
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "tresoar", "access": "13-07", "inv": "x"})[0], 400)
        code, job = self.call("/api/books", "POST", {"collection": "proef", "kind": "tresoar", "access": "13-07", "inv": 77, "size": 2000})
        self.assertEqual((code, job["book"]), (201, "0077"))
        code, job2 = self.call("/api/books", "POST", {"collection": "proef", "kind": "tresoar", "access": "13-07", "inv": 78})
        code, job3 = self.call("/api/books", "POST", {"collection": "proef", "kind": "tresoar", "access": "13-07", "inv": 79})
        self.assertEqual(self.call(f"/api/jobs/{job3['id']}", "DELETE")[1]["state"], "stopped")   # cancelled while waiting
        B.run_pending()
        jobs = {j["book"]: j for j in self.call("/api/jobs")[1]}
        self.assertEqual((jobs["0077"]["state"], jobs["0077"]["total"]), ("done", 11))
        self.assertEqual(len(list((self.root / "0077").glob("*.jpg"))), 11)
        self.assertEqual((self.root / "0077" / ".dl_done").read_text(), "11")
        self.assertEqual(jobs["0078"]["state"], "failed")
        self.assertIn("is not online", jobs["0078"]["message"])
        self.assertFalse((self.root / "0078").exists())
        self.assertEqual(self.call(f"/api/jobs/{job['id']}", "DELETE")[0], 400)   # finished: cannot be stopped
        self.assertTrue(all("Loghi" not in u for u in asked))
        import shutil
        shutil.rmtree(self.root / "0077")
        server._vol_cache.clear()

    def test_add_book_again_after_a_break(self):
        """A job that broke off goes on when the same book is added again; a scan Tresoar does not have is no failure."""
        import books
        import re
        import shutil
        B = server.BOOKS
        B.min_free_gb = 0
        shelf = {"0081": {"online": 30, "gap": {16}}, "0083": {"online": 10, "gap": set()}}
        down, fetched, S = {7}, [], {"broken": False, "seen_full": False}

        def fake(url, timeout=120):
            inv = re.search(r"_(\d{4})%2F", url).group(1)
            num = url.rsplit("_", 1)[1].split(".")[0]
            scan, full = int(num), "/80x80/" not in url
            if inv not in shelf or len(num) != 6:
                return False
            if full:
                S["seen_full"] = True
                fetched.append((inv, scan, url.split("/thumb/")[1].split("/")[0]))
                if scan in down:
                    return None                                 # network trouble
            if S["broken"] and (not full and S["seen_full"] or full and scan > 4):
                return False                                    # a server out of order says "not there" for everything
            book = shelf[inv]
            return (b"\xff\xd8" + bytes(1500)) if scan <= book["online"] and scan not in book["gap"] else False

        B.fetch = fake
        add = {"collection": "proef", "kind": "tresoar", "access": "13-16", "inv": 81, "size": 2000}
        self.assertEqual(self.call("/api/books", "POST", add)[0], 201)
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        # scan 16 is a gap right where the count looks (2, 4, 8, 16): the book is not cut short there
        self.assertEqual((job["state"], job["total"]), ("failed", 30))
        self.assertIn("1 of 30 scans failed (first: scan 7). Add the book again", job["message"])
        self.assertEqual(len(list((self.root / "0081").glob("*.jpg"))), 28)
        self.assertFalse((self.root / "0081" / ".dl_done").exists())
        # the same name for another source stays refused
        self.assertEqual(self.call("/api/books", "POST", dict(add, inv=83, book="0081"))[0], 400)
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "0081",
                                                          "path": str(self.root / "0081")})[0], 400)
        # added again, as the message says: only what is missing is asked, at the size of the scans that are there
        down.clear(); fetched.clear()
        code, job = self.call("/api/books", "POST", dict(add, size=3000))
        self.assertEqual((code, job["size"]), (201, 2000))
        self.assertEqual(self.call("/api/books", "POST", add)[0], 400)             # already being added
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        self.assertEqual((job["state"], job["absent"]), ("done", [16]))
        self.assertEqual(job["message"], "Done: 29 scans downloaded. Scan 16 is not online at Tresoar. "
                                         "The book is now in the list with the state to do.")
        self.assertEqual(sorted(set(fetched)), [("0081", 7, "2000x2000"), ("0081", 16, "2000x2000")])
        self.assertEqual(len(list((self.root / "0081").glob("*.jpg"))), 29)
        self.assertEqual((self.root / "0081" / ".dl_done").read_text(), "29")
        self.assertEqual(self.call("/api/books", "POST", add)[0], 400)             # finished: the book exists
        # a server that is out of order half-way: "not there" for every scan is not believed
        S.update(broken=True, seen_full=False)
        add = dict(add, inv=83)
        self.assertEqual(self.call("/api/books", "POST", add)[0], 201)
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        self.assertEqual(job["state"], "failed")
        self.assertIn("6 of 10 scans failed (first: scan 5)", job["message"])
        self.assertFalse((self.root / "0083" / ".dl_done").exists())
        S["broken"] = False
        self.assertEqual(self.call("/api/books", "POST", add)[0], 201)
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        self.assertEqual((job["state"], job["message"].split(". ")[0]), ("done", "Done: 10 scans downloaded"))
        self.assertEqual(len(list((self.root / "0083").glob("*.jpg"))), 10)
        # network trouble while counting is not the end of the book
        S["seen_full"] = False
        B.fetch = lambda url, timeout=120: None if url.endswith("_000008.jp2") else fake(url, timeout)
        shelf["0084"] = {"online": 10, "gap": set()}
        self.assertEqual(self.call("/api/books", "POST", dict(add, inv=84))[0], 201)
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        self.assertEqual((job["state"], job["message"]), ("failed", books.UNREACHABLE))
        self.assertFalse((self.root / "0084").exists())
        B.fetch = fake
        # a book whose scan 1 is missing at Tresoar (13-43 inv. 4) is still online: it starts at scan 2
        shelf["0085"] = {"online": 12, "gap": {1}}
        self.assertEqual(self.call("/api/books", "POST", dict(add, inv=85))[0], 201)
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        self.assertEqual((job["state"], job["total"], job["absent"]), ("done", 12, [1]))
        self.assertEqual(len(list((self.root / "0085").glob("*.jpg"))), 11)
        # a copy from a folder that was stopped half-way goes on as well
        src = Path(TMP.name) / "bron_half"
        src.mkdir(exist_ok=True)
        for i in (1, 2, 3):
            (src / f"{i:06d}.jpg").write_bytes(b"\xff\xd8" + bytes(2000))
        other = Path(TMP.name) / "bron_anders"
        other.mkdir(exist_ok=True)
        (other / "000001.jpg").write_bytes(b"\xff\xd8" + bytes(2000))
        folder = {"collection": "proef", "kind": "folder", "book": "half_map", "path": str(src)}
        self.assertEqual(self.call("/api/books", "POST", folder)[0], 201)
        looks = []

        def guard(job, dest):
            looks.append(1)
            if len(looks) == 2:
                raise books.Stopped("Stopped at your request. What has arrived is kept.")

        B._guard = guard
        try:
            B.run_pending()
        finally:
            del B._guard
        self.assertEqual(self.call("/api/jobs")[1][0]["state"], "stopped")
        self.assertEqual([f.name for f in (self.root / "half_map").iterdir()], ["000001.jpg"])
        self.assertEqual(self.call("/api/books", "POST", dict(folder, path=str(other)))[0], 400)   # another folder
        self.assertEqual(self.call("/api/books", "POST", folder)[0], 201)
        B.run_pending()
        job = self.call("/api/jobs")[1][0]
        self.assertEqual((job["state"], job["done"]), ("done", 3))
        self.assertEqual(sorted(f.name for f in (self.root / "half_map").iterdir()), ["000001.jpg", "000002.jpg", "000003.jpg"])
        for name in ("0081", "0083", "0085", "half_map"):
            shutil.rmtree(self.root / name)
        server._vol_cache.clear()

    # ---- reading queue
    def make_book(self, name, n):
        d = self.root / name
        d.mkdir()
        for i in range(1, n + 1):
            (d / f"{i:06d}.jpg").write_bytes(b"\xff\xd8" + bytes(50))
        server._vol_cache.clear()
        return d

    def drop_book(self, name):
        import shutil
        shutil.rmtree(self.root / name)
        server._vol_cache.clear()
        self.call("/api/queue/clear", "POST", {})

    def queue_setup(self, chunk=2):
        E = self.engine
        E.calls.clear(); E.events.clear(); E.fail, E.blank, E.no_text = set(), set(), set(); E.down = E.busy = False
        server.QUEUE.settle = 0
        code, q = self.call("/api/queue/settings", "PUT", {"models_dir": str(self.models), "chunk": chunk, "cpus": 2, "cpus_night": 0, "paused": False})
        self.assertEqual((code, q["models"], q["problem"]), (200, ["m1", "m2"], None))
        return server.QUEUE

    def test_queue_reads_book_in_chunks(self):
        Q, E = self.queue_setup(), self.engine
        book = self.make_book("qbook", 5)
        E.blank, E.no_text = {"000002"}, {"000004"}
        info = {b["name"]: b for b in self.call("/api/queue/books?c=proef")[1]}
        self.assertEqual((info["qbook"]["todo"], info["qbook"]["queued"]), (5, None))
        body = {"collection": "proef", "books": ["qbook"], "model": "m1"}
        self.assertEqual(self.call("/api/queue", "POST", dict(body, model="no_config"))[0], 400)
        self.assertEqual(self.call("/api/queue", "POST", dict(body, books=["nope"]))[0], 400)
        self.assertEqual(self.call("/api/queue", "POST", dict(body, books=[]))[0], 400)
        code, r = self.call("/api/queue", "POST", body)
        self.assertEqual((code, r["added"][0]["state"], r["added"][0]["total"]), (201, "waiting", 5))
        self.assertEqual(self.call("/api/queue", "POST", body)[0], 400)          # already in the queue
        vols = {v["name"]: v for v in self.call("/api/volumes?c=proef")[1]}
        self.assertTrue(vols["qbook"]["queued"])
        Q.run_pending()
        it = self.call("/api/queue")[1]["items"][-1]
        self.assertEqual((it["state"], it["done"], it["failed"]), ("done", 5, ["000004"]))
        self.assertIn("000004", it["message"])
        self.assertEqual((book / "txt" / "000001.txt").read_text(encoding="utf-8"), "text of scan 000001\n")
        self.assertEqual((book / "txt" / "000002.txt").read_text(encoding="utf-8"), "\n")   # blank page: read, no text
        self.assertFalse((book / "txt" / "000004.txt").exists())                 # failed twice: skipped
        self.assertEqual(sorted(f.name for f in (book / "page").iterdir()), ["000001.xml", "000002.xml", "000003.xml", "000005.xml"])
        self.assertFalse((book / readqueue.WORK_DIR).exists())
        self.assertFalse((book / "txt" / ".done").exists())
        self.assertEqual(len(list(book.glob("*.jpg"))), 5)                       # scans untouched
        lines = [c[1] for c in E.calls if c[0] == "lines"]
        self.assertEqual(lines, [["000001", "000002"], ["000003", "000004"], ["000005"], ["000004"]])
        self.assertTrue(all(c[2] == 2 for c in E.calls))                         # the thread setting is used
        info = {b["name"]: b for b in self.call("/api/queue/books?c=proef")[1]}
        self.assertEqual((info["qbook"]["todo"], info["qbook"]["skipped"]), (0, 1))
        self.assertEqual(self.call("/api/queue", "POST", body)[0], 400)          # nothing left to read
        # the skipped scan again, on request; and a scan whose earlier read failed (lines but no text)
        E.no_text = set()
        (book / "txt" / "000001.txt").write_text("\n", encoding="utf-8")
        (book / "page" / "000001.xml").write_text(page_xml("000001"), encoding="utf-8")
        st = readqueue.scan_state(book)
        self.assertEqual((st["todo"], st["failed_before"], st["skipped"]), (["000001"], ["000001"], ["000004"]))
        (book / "txt" / "000003.txt").write_text("\n", encoding="utf-8")      # read, but Loghi saw no text: not a failure
        (book / "page" / "000003.xml").write_text(page_xml("000003", "x").replace("<Unicode>x<", "<Unicode><"), encoding="utf-8")
        self.assertEqual(readqueue.scan_state(book)["todo"], ["000001"])
        code, r = self.call("/api/queue", "POST", dict(body, retry_skipped=True))
        self.assertEqual((code, r["added"][0]["total"]), (201, 2))
        Q.run_pending()
        self.assertEqual(self.call("/api/queue")[1]["items"][-1]["state"], "done")
        self.assertEqual((book / "txt" / "000004.txt").read_text(encoding="utf-8"), "text of scan 000004\n")
        self.assertEqual((book / "txt" / "000001.txt").read_text(encoding="utf-8"), "text of scan 000001\n")
        self.assertTrue((book / "page" / "000001.xml.bak").exists())             # the replaced file is kept
        self.assertTrue((book / "txt" / ".done").exists())
        vols = {v["name"]: v for v in self.call("/api/volumes?c=proef")[1]}
        self.assertEqual((vols["qbook"]["state"], vols["qbook"]["txt"]), ("done", 5))
        self.drop_book("qbook")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "needs Pillow (pip install pillow)")
    def test_queue_reads_again_enlarged(self):
        from PIL import Image
        Q, E = self.queue_setup(), self.engine
        book = self.make_book("big", 3)
        for f in book.glob("*.jpg"):
            Image.new("RGB", (10, 8), "white").save(f)
        body = {"collection": "proef", "books": ["big"], "model": "m1"}
        self.call("/api/queue", "POST", body)
        Q.run_pending()
        self.assertEqual(self.call("/api/queue", "POST", body)[0], 400)          # nothing left to read
        seen = []
        run = E.run
        def spy(name, image, opts, cmd, work, cpus, log):
            if name.endswith("-lines"):
                seen.extend(Image.open(f).size for f in Path(work).glob("*.jpg"))
            return run(name, image, opts, cmd, work, cpus, log)
        E.run = spy
        try:
            self.assertEqual(self.call("/api/queue", "POST", dict(body, enlarge=5))[0], 400)
            code, r = self.call("/api/queue", "POST", dict(body, enlarge=2))
            self.assertEqual((code, r["added"][0]["total"], r["added"][0]["enlarge"]), (201, 3, 2))
            Q.run_pending()
        finally:
            E.run = run
        self.assertEqual(seen, [(20, 16)] * 3)                                   # Loghi saw the enlarged copies
        self.assertEqual(Image.open(book / "000001.jpg").size, (10, 8))          # the scan itself is untouched
        xml = (book / "page" / "000001.xml").read_text(encoding="utf-8")
        self.assertIn('points="0,0 4,0 4,4 0,4"', xml)                           # coordinates scaled back to the scan
        self.assertIn('imageWidth="5"', xml)
        self.assertTrue((book / "page" / "000001.xml.bak").exists())
        self.assertEqual(readqueue.read_marker(book)["enlarged"], {"000001": 2, "000002": 2, "000003": 2})
        self.assertEqual(self.call("/api/queue", "POST", dict(body, enlarge=2))[0], 400)   # all done this way
        self.assertEqual(readqueue.scan_state(book)["todo"], [])
        self.assertEqual(readqueue.read_marker(book)["models"], {"000001": "m1", "000002": "m1", "000003": "m1"})
        code, r = self.call("/api/queue", "POST", dict(body, enlarge=2, model="m2"))   # another model: all again
        self.assertEqual((code, r["added"][0]["total"]), (201, 3))
        Q.run_pending()
        self.assertEqual(set(readqueue.read_marker(book)["models"].values()), {"m2"})
        self.assertEqual(self.call("/api/queue", "POST", dict(body, enlarge=2, model="m2"))[0], 400)
        self.drop_book("big")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "needs Pillow (pip install pillow)")
    def test_queue_reads_again_at_scan_size(self):
        from PIL import Image
        Q, E = self.queue_setup(), self.engine
        book = self.make_book("large", 2)
        for f in book.glob("*.jpg"):
            Image.new("RGB", (10, 8), "white").save(f)
        body = {"collection": "proef", "books": ["large"], "model": "m1"}
        self.call("/api/queue", "POST", body)
        Q.run_pending()
        seen = []
        run, limit = E.run, readqueue.LARGE_SCAN
        def spy(name, image, opts, cmd, work, cpus, log):
            if name.endswith("-lines"):
                seen.extend(Image.open(f).size for f in Path(work).glob("*.jpg"))
            return run(name, image, opts, cmd, work, cpus, log)
        E.run = spy
        try:
            code, r = self.call("/api/queue", "POST", dict(body, enlarge=1, model="m2"))   # again, not enlarged
            self.assertEqual((code, r["added"][0]["total"], r["added"][0]["enlarge"]), (201, 2, 1))
            self.assertIn("at the size of the scan", r["added"][0]["message"])
            Q.run_pending()
            self.assertEqual(seen, [(10, 8)] * 2)                                # Loghi saw the scans at their own size
            xml = (book / "page" / "000001.xml").read_text(encoding="utf-8")
            self.assertIn('points="1,1 9,1 9,9 1,9"', xml)                       # coordinates left as they are
            self.assertIn('imageWidth="10"', xml)
            self.assertTrue((book / "page" / "000001.xml.bak").exists())
            marker = readqueue.read_marker(book)
            self.assertEqual(marker["enlarged"], {"000001": 1, "000002": 1})
            self.assertEqual(set(marker["models"].values()), {"m2"})
            self.assertEqual(self.call("/api/queue", "POST", dict(body, enlarge=1, model="m2"))[0], 400)   # done this way
            # "auto": small scans are enlarged twice, scans that are large already are read at their own size
            self.assertEqual(readqueue.suggest_enlarge(book), 2)
            self.assertEqual(self.call("/api/queue", "POST", dict(body, enlarge="car"))[0], 400)
            readqueue.LARGE_SCAN = 10
            self.assertEqual(readqueue.suggest_enlarge(book), 1)
            code, r = self.call("/api/queue", "POST", dict(body, enlarge="auto"))
            self.assertEqual((code, r["added"][0]["enlarge"], r["added"][0]["total"]), (201, 1, 2))
            readqueue.LARGE_SCAN = limit
            self.call("/api/queue/" + r["added"][0]["id"], "DELETE")
            code, r = self.call("/api/queue", "POST", dict(body, enlarge="auto"))
            self.assertEqual((code, r["added"][0]["enlarge"]), (201, 2))
            self.call("/api/queue/" + r["added"][0]["id"], "DELETE")
        finally:
            E.run, readqueue.LARGE_SCAN = run, limit
        self.drop_book("large")

    def test_queue_step_failure_is_narrowed_down(self):
        Q, E = self.queue_setup(chunk=4), self.engine
        book = self.make_book("qfail", 4)
        E.fail = {"000003"}
        self.call("/api/queue", "POST", {"collection": "proef", "books": ["qfail"], "model": "m2"})
        Q.run_pending()
        it = self.call("/api/queue")[1]["items"][-1]
        self.assertEqual((it["state"], it["failed"], it["model"]), ("done", ["000003"], "m2"))
        self.assertEqual(sorted(f.name for f in (book / "txt").iterdir()), ["000001.txt", "000002.txt", "000004.txt"])
        self.assertEqual(readqueue.read_marker(book)["failed"].keys(), {"000003"})
        # a step that fails on everything stops the book and marks nothing as skipped
        self.make_book("qbad", 3)
        E.fail = {"000001", "000002", "000003"}
        self.call("/api/queue", "POST", {"collection": "proef", "books": ["qbad"], "model": "m1"})
        Q.run_pending()
        it = self.call("/api/queue")[1]["items"][-1]
        self.assertEqual(it["state"], "failed")
        self.assertIn("keeps failing", it["message"])
        self.assertEqual(readqueue.read_marker(self.root / "qbad"), {})
        self.drop_book("qfail")
        self.drop_book("qbad")

    def gpu_setup(self, card="ok", chunk=2):
        Q, E = self.queue_setup(chunk), self.engine
        E.card, E.card_fails, E.card_lies, E.on_card, E.card_asked, E.leftovers = card, (), (), [], 0, []
        Q._gpu, Q.gpu_failed = (0.0, None), {}
        self.assertEqual(Q.data["gpu"], "off")          # the default; these tests switch it on
        Q.data["gpu"] = "auto"
        def back():
            E.card, E.card_fails, E.card_lies = "none", (), ()
            Q._gpu, Q.gpu_failed = (0.0, None), {}
            Q.data.update(gpu="off", rate=None, rate_on="cpu")
        self.addCleanup(back)
        return Q, E

    def read_book(self, name, scans):
        book = self.make_book(name, scans)
        self.addCleanup(self.drop_book, name)
        self.call("/api/queue", "POST", {"collection": "proef", "books": [name], "model": "m1"})
        server.QUEUE.run_pending()
        return book, self.call("/api/queue")[1]["items"][-1]

    def test_graphics_card_is_used_when_it_works(self):
        Q, E = self.gpu_setup()
        self.assertFalse(self.call("/api/queue")[1]["gpu_in_use"])      # the page never waits for the card
        self.assertEqual(E.card_asked, 0)
        Q.data.update(rate=99.0, rate_on="cpu")
        _, it = self.read_book("gpu1", 4)
        self.assertEqual((it["state"], it["failed"]), ("done", []))
        self.assertEqual({(s, c) for s, c in E.on_card}, {("lines", True), ("baselines", False), ("cut", False),
                                                          ("htr", True), ("merge", False), ("order", False)})
        self.assertEqual(E.card_asked, 1)                               # asked once, not for every chunk
        q = self.call("/api/queue")[1]
        self.assertTrue(q["gpu_in_use"])
        self.assertLess(q["rate"], 20)                                  # the speed of the processor does not count
        # off in the settings; anything else is refused
        self.assertEqual(self.call("/api/queue/settings", "PUT", {"gpu": "yes"})[0], 400)
        code, q = self.call("/api/queue/settings", "PUT", {"gpu": "off"})
        self.assertEqual((code, q["settings"]["gpu"], q["gpu_in_use"]), (200, "off", False))
        E.on_card = []
        self.assertEqual(self.read_book("gpu2", 2)[1]["state"], "done")
        self.assertFalse(any(c for _, c in E.on_card))
        # a card that Docker cannot reach
        self.call("/api/queue/settings", "PUT", {"gpu": "auto"})
        E.card, Q._gpu, E.on_card = "refused", (0.0, None), []
        self.assertEqual(self.read_book("gpu3", 2)[1]["state"], "done")
        self.assertFalse(any(c for _, c in E.on_card))
        h = self.call("/api/health?fresh=1")[1]["gpu"]
        self.assertEqual((h["state"], h["why"], h["mode"], h["failing"]), ("refused", "driver", "auto", []))

    def test_graphics_card_is_left_alone_until_it_is_switched_on(self):
        Q, E = self.gpu_setup()
        Q.data["gpu"] = "off"
        self.assertEqual(self.read_book("gpu_off", 2)[1]["state"], "done")
        self.assertFalse(any(c for _, c in E.on_card))
        h = self.call("/api/health?fresh=1")[1]["gpu"]
        self.assertEqual((h["state"], h["mode"]), ("unknown", "off"))
        self.assertEqual(E.card_asked, 0)               # not by the queue and not by the check either
        code, q = self.call("/api/queue/settings", "PUT", {"cpus": 1})
        self.assertEqual((code, q["settings"]["gpu"]), (200, "off"))        # another setting does not switch it on
        self.call("/api/queue/settings", "PUT", {"gpu": "auto"})
        self.assertEqual(self.read_book("gpu_on", 2)[1]["state"], "done")   # at once, not after GPU_KEEP seconds
        self.assertEqual({s for s, c in E.on_card if c}, {"lines", "htr"})

    def test_graphics_card_that_fails_costs_no_scan(self):
        Q, E = self.gpu_setup()
        for how in ("card_fails", "card_lies"):
            E.card_fails, E.card_lies, E.on_card = (), (), []
            Q.gpu_failed.clear()
            setattr(E, how, ("htr",))
            book, it = self.read_book("gpu_" + how, 6)
            self.assertEqual((it["state"], it["failed"]), ("done", []))
            self.assertEqual(len(list((book / "txt").glob("*.txt"))), 6)
            # reading goes wrong on the card twice and then stays on the processor; the lines are still found on it
            self.assertEqual([c for s, c in E.on_card if s == "htr"], [True, False, True, False, False], how)
            self.assertEqual([c for s, c in E.on_card if s == "lines"], [True] * 3)
            self.assertEqual(Q.gpu()["failing"], ["htr"])
        self.assertEqual(self.call("/api/health?fresh=1")[1]["gpu"]["failing"], [])     # a new chance
        for how in ("card_fails", "card_lies"):
            E.card_fails, E.card_lies, E.on_card = (), (), []
            Q.gpu_failed.clear()
            setattr(E, how, ("lines",))
            self.assertEqual(self.read_book("gpu_lines_" + how, 2)[1]["failed"], [])
            self.assertEqual([c for s, c in E.on_card if s == "lines"], [True, False])
        self.assertEqual(E.leftovers, [])               # what the card left half done was cleared away
        # a scan that fails everywhere is found with the processor, and the card is not blamed for it
        E.card_lies, E.fail, E.on_card = (), {"000003"}, []
        Q.gpu_failed.clear()
        _, it = self.read_book("gpu_scan", 4)
        self.assertEqual((it["state"], it["failed"]), ("done", ["000003"]))
        self.assertEqual(Q.gpu_failed, {})
        # Docker that stops is not the fault of the card
        E.fail, E.down, E.card_fails, E.on_card = set(), False, (), []
        run, stopped = E.run, []
        def spy(name, *a):
            if name.endswith("-lines") and not stopped:
                stopped.append(1)
                E.down = True
                Q.poll, old = 0.01, Q.poll
                threading.Timer(0.3, lambda: (setattr(E, "down", False), setattr(Q, "poll", old), Q.wake.set())).start()
                return 1
            return run(name, *a)
        E.run = spy
        try:
            self.assertEqual(self.read_book("gpu_down", 2)[1]["failed"], [])
        finally:
            del E.run
        self.assertEqual(Q.gpu_failed, {})
        self.assertEqual([c for s, c in E.on_card if s == "lines"], [True])     # not tried with the processor in between

    def test_what_docker_says_about_the_graphics_card(self):
        import subprocess
        d = readqueue.DockerEngine()
        d.exe = "docker"
        which, run = readqueue.shutil.which, readqueue.subprocess.run
        said = {"host": (0, "NVIDIA GeForce RTX 4070, 12282\n", ""), "image": (0, "123\n", ""), "card": (0, "NVIDIA GeForce RTX 4070, 12282\n", "")}
        seen = []
        def fake(argv, **k):
            seen.append(argv)
            key = "host" if argv[0] == "nvidia-smi" else "image" if "inspect" in argv else "card" if "run" in argv else "other"
            if said.get(key) == "slow":
                raise subprocess.TimeoutExpired(argv, 1)
            return subprocess.CompletedProcess(argv, *said.get(key, (0, "", "")))
        try:
            readqueue.shutil.which = lambda n: n
            readqueue.subprocess.run = fake
            readqueue.sys, rsys = __import__("types").SimpleNamespace(platform="linux"), readqueue.sys
            g = d.gpu()
            self.assertEqual((g["state"], g["cards"]), ("ok", [{"name": "NVIDIA GeForce RTX 4070", "mem": 12282 * 1048576}]))
            argv = next(a for a in seen if "run" in a)
            self.assertEqual(argv[argv.index("--pull") + 1], "never")       # checking never starts a download
            self.assertEqual(argv[argv.index("--gpus") + 1], "all")
            seen.clear()
            self.assertEqual((d.gpu(probe=False)["state"], len(d.gpu(probe=False)["cards"])), ("unknown", 1))
            self.assertFalse([a for a in seen if a[0] != "nvidia-smi"])     # switched off: Docker is not asked
            said["card"] = (125, "", "nvidia-container-cli: requirement error: unsatisfied condition: cuda>=12.8, please update your driver")
            self.assertEqual((d.gpu()["state"], d.gpu()["why"]), ("refused", "driver"))
            said["card"] = (125, "", "could not select device driver \"\" with capabilities: [[gpu]]")
            self.assertEqual((d.gpu()["state"], d.gpu()["why"]), ("refused", "docker"))
            said["card"] = "slow"
            self.assertEqual(d.gpu()["state"], "refused")
            self.assertEqual(seen[-1][1:3], ["rm", "-f"])                   # the container that hangs is removed
            said["image"] = (1, "", "")
            self.assertEqual(d.gpu()["state"], "unknown")
            said["host"] = (9, "NVIDIA-SMI has failed", "")
            self.assertEqual(d.gpu()["state"], "none")
            seen.clear()
            readqueue.shutil.which = lambda n: None
            self.assertEqual((d.gpu()["state"], seen), ("none", []))        # no driver: Docker is not even asked
        finally:
            readqueue.shutil.which, readqueue.subprocess.run, readqueue.sys = which, run, rsys
        self.assertEqual(readqueue.nvidia_cards("Orin, [N/A]\nrubbish\n"), [{"name": "Orin", "mem": None}])
        for gpu, device, number in (((), "cpu", "--gpu -1 "), (("lines", "htr"), "cuda", "--gpu 0 ")):
            steps = {s[1]: s for s in readqueue.pipeline("m1", 4, "/m", gpu)}
            self.assertEqual(steps["lines"][4][-1], device)
            self.assertIn(number, steps["htr"][4][-1])
            self.assertEqual("\nTF_FORCE_GPU_ALLOW_GROWTH=true TF_GPU_ALLOCATOR=cuda_malloc_async TF_USE" in steps["htr"][4][-1], bool(gpu))
            self.assertEqual([s for s in steps if "--gpus" in steps[s][3]], list(gpu))

    def test_queue_order_pause_and_waiting(self):
        import time
        Q, E = self.queue_setup(), self.engine
        for name in ("qa", "qb", "qc"):
            self.make_book(name, 1)
        self.assertTrue(self.call("/api/queue/settings", "PUT", {"paused": True})[1]["paused"])
        _, r = self.call("/api/queue", "POST", {"collection": "proef", "books": ["qa", "qb", "qc"], "model": "m1"})
        a, b, c = r["added"]
        Q.run_pending()                                                          # paused: nothing starts
        self.assertEqual(E.calls, [])
        self.assertEqual(self.call(f"/api/queue/{c['id']}", "PUT", {"move": "top"})[0], 200)
        self.assertEqual(self.call(f"/api/queue/{a['id']}", "PUT", {"move": "down"})[0], 200)
        self.assertEqual(self.call(f"/api/queue/{a['id']}", "PUT", {"move": "sideways"})[0], 400)
        self.assertEqual(self.call(f"/api/queue/{b['id']}", "PUT", {"model": "m2"})[1]["model"], "m2")
        self.assertEqual(self.call(f"/api/queue/{b['id']}", "PUT", {"model": "nope"})[0], 400)
        waiting = [i["book"] for i in self.call("/api/queue")[1]["items"] if i["state"] == "waiting"]
        self.assertEqual(waiting, ["qc", "qb", "qa"])
        self.assertEqual(self.call(f"/api/queue/{a['id']}", "DELETE")[0], 200)   # a waiting book is taken off
        self.assertEqual(self.call("/api/queue/settings", "PUT", {"cpus": 999})[0], 400)
        # Docker down, then another Loghi run active: the queue waits and continues by itself
        E.down, Q.poll = True, 0.02
        self.call("/api/queue/settings", "PUT", {"paused": False})
        th = threading.Thread(target=Q.run_pending)
        th.start()
        item = lambda: next(i for i in self.call("/api/queue")[1]["items"] if i["book"] == "qc")
        for _ in range(200):
            if "Docker is not running" in item()["message"]:
                break
            time.sleep(0.02)
        self.assertIn("Docker is not running", item()["message"])
        E.busy, E.down = "loghi-api", False
        for _ in range(200):
            if "another Loghi run" in item()["message"]:
                break
            time.sleep(0.02)
        self.assertIn("another Loghi run", item()["message"])
        self.assertIn("stop it with: docker stop loghi-api", item()["message"])
        self.assertEqual([c for c in E.calls if c[0] == "lines"], [])
        E.busy = False
        Q.wake.set()
        th.join(20)
        done = [(i["book"], i["state"]) for i in self.call("/api/queue")[1]["items"]]
        self.assertEqual(done, [("qc", "done"), ("qb", "done")])
        self.assertEqual([c[1] for c in E.calls if c[0] == "lines"], [["000001"], ["000001"]])
        self.assertTrue((self.root / "qa").is_dir() and not (self.root / "qa" / "txt").exists())
        self.assertEqual(self.call("/api/queue/clear", "POST", {})[1]["removed"], 2)
        Q.poll = 30
        for name in ("qa", "qb", "qc"):
            self.drop_book(name)

    def test_queue_restart_and_add_then_read(self):
        Q = self.queue_setup()
        d = Path(TMP.name) / "restart"
        d.mkdir()
        (d / "queue.json").write_text(json.dumps({"paused": True, "items": [
            {"id": "ab12", "collection": "proef", "book": "0002", "model": "m1", "state": "running", "total": 2, "done": 1}]}))
        q2 = readqueue.Queue(server, d, d, self.engine)
        self.assertEqual((q2.data["items"][0]["state"], q2.data["paused"]), ("waiting", True))
        # a book that is added with "read it afterwards" goes into the queue by itself
        B = server.BOOKS
        B.min_free_gb = 0
        src = Path(TMP.name) / "bron2"
        src.mkdir()
        (src / "000001.jpg").write_bytes(b"\xff\xd8" + bytes(2000))
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "qnew", "path": str(src), "read_model": "nope"})[0], 400)
        self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "qnew", "path": str(src), "read_model": "m1"})[0], 201)
        B.run_pending()
        self.assertIn("reading queue", self.call("/api/jobs")[1][0]["message"])
        Q.run_pending()
        self.assertEqual((self.root / "qnew" / "txt" / "000001.txt").read_text(encoding="utf-8"), "text of scan 000001\n")
        self.drop_book("qnew")

    def test_migrate_dutch_names(self):
        d = Path(TMP.name) / "old_settings"
        d.mkdir()
        (d / "namen.json").write_text(json.dumps({"names": [{"id": "1", "label": "Jan", "mode": "ruim"}, {"id": "2", "label": "Piet", "mode": "precies"}]}))
        (d / "taken.json").write_text(json.dumps({"jobs": [{"id": "1", "kind": "map", "state": "klaar", "toegang": "13-07"}]}))
        (d / "collecties.json").write_text(json.dumps({"collections": []}))
        keep = server.SETTINGS_DIR
        server.SETTINGS_DIR = d
        try:
            server.migrate_dutch_names()
            server.migrate_dutch_names()    # a second time changes nothing
        finally:
            server.SETTINGS_DIR = keep
        self.assertEqual(sorted(f.name for f in d.iterdir()), ["collections.json", "jobs.json", "names.json"])
        self.assertEqual([n["mode"] for n in json.loads((d / "names.json").read_text())["names"]], ["fuzzy", "exact"])
        job = json.loads((d / "jobs.json").read_text())["jobs"][0]
        self.assertEqual((job["kind"], job["state"], job["access"]), ("folder", "done", "13-07"))

    def test_translations_are_complete_and_built(self):
        import tools_i18n_build
        here = Path(server.__file__).parent
        data = json.loads((here / "lang" / "translations.json").read_text(encoding="utf-8"))
        for key, tr in data.items():
            for lang in ("nl", "fy"):
                self.assertTrue(tr.get(lang), f"no {lang} text for {key}")
                self.assertEqual(tools_i18n_build.marks(tr[lang]), tools_i18n_build.marks(key), f"placeholders differ in {lang}: {key}")
        page = (here / "index.html").read_text(encoding="utf-8")
        block = page[page.index("/*I18N*/const I18N = ") + len("/*I18N*/const I18N = "):page.index(";/*I18N-END*/")]
        built = json.loads(block.replace("<\/", "</"))
        self.assertEqual(built["nl"], {k: v["nl"] for k, v in data.items()})     # run tools_i18n_build.py after a change
        self.assertEqual(built["fy"], {k: v["fy"] for k, v in data.items()})

    def test_login_slows_a_name_down_but_never_locks_it_out(self):
        import auth
        a = auth.Auth(Path(TMP.name) / "accounts2")
        pw = auth.make_password()
        a.set_user("Beheer", "admin", pw)
        for i in range(auth.MAX_FAILS):                  # a stranger guesses, each time from another address
            self.assertEqual(a.login("beheer", "wrong", f"10.0.0.{i}")[1], "wrong")
        self.assertEqual(a.login("beheer", pw, "10.0.1.1")[1], "slow")       # the owner must wait a few seconds, no more
        gap, auth.NAME_GAP = auth.NAME_GAP, 0
        try:
            self.assertTrue(a.login("beheer", pw, "10.0.1.1")[0])
        finally:
            auth.NAME_GAP = gap
        for i in range(auth.MAX_FAILS):                  # one address that keeps guessing does have to wait
            a.login(f"name{i}", "wrong", "10.9.9.9")
        self.assertEqual(a.login("beheer", pw, "10.9.9.9")[1], "wait")
        auth.Auth(a.file.parent).set_user("nieuw", "viewer", pw)             # made while the server runs
        token = a.login("nieuw", pw, "10.0.2.2")[0]
        self.assertEqual(a.session(token)["role"], "viewer")
        auth.Auth(a.file.parent).set_user("nieuw", "admin", pw)              # a changed role counts at once
        self.assertEqual(a.session(token)["role"], "admin")
        # strangers keep guessing at a name from ever new addresses: the address the owner logged in from gets through
        for i in range(auth.MAX_FAILS + 2):
            a.login("beheer", "wrong", f"10.1.0.{i}")
        self.assertEqual(a.login("beheer", pw, "10.3.3.3")[1], "slow")       # a new address has to wait
        self.assertTrue(a.login("beheer", pw, "10.0.1.1")[0])                # the address of the earlier login does not

    def test_parallel_logins_keep_to_the_limits(self):
        # many attempts at the same time: they see each other's count, and at most HASH_AT_ONCE tests run at once
        # (each takes 16 MB), so a flood can neither pass the limits nor use up the memory of the server
        import auth
        a = auth.Auth(Path(TMP.name) / "accounts5")
        pw = auth.make_password()
        a.set_user("Beheer", "admin", pw)
        token = a.login("beheer", pw, "10.7.0.1")[0]
        lock, now_running, most, tested, real_hash = threading.Lock(), [0], [0], [], auth._hash

        def counted(p, salt):
            with lock:
                now_running[0] += 1
                most[0] = max(most[0], now_running[0])
                tested.append(p)
            try:
                return real_hash(p, salt)
            finally:
                with lock:
                    now_running[0] -= 1

        def at_once(job, n, ready):
            """Start n attempts while no test may run; let the tests go once `ready` holds."""
            out = []
            tested.clear()
            for _ in range(auth.HASH_AT_ONCE):
                auth._TURNS.acquire()
            try:
                threads = [threading.Thread(target=lambda i=i: out.append(job(i))) for i in range(n)]
                for t in threads:
                    t.start()
                for _ in range(400):
                    if ready(out):
                        break
                    threading.Event().wait(0.01)
            finally:
                for _ in range(auth.HASH_AT_ONCE):
                    auth._TURNS.release()
            for t in threads:
                t.join()
            return out

        auth._hash = counted
        try:
            # 40 guesses at once from one address: MAX_FAILS are tested, the others wait 15 minutes untested
            out = at_once(lambda i: a.login("niemand", f"fout{i}", "10.7.7.7")[1], 40,
                          lambda out: len(out) == 40 - auth.MAX_FAILS)
            self.assertEqual((out.count("wrong"), out.count("wait")), (auth.MAX_FAILS, 40 - auth.MAX_FAILS))
            self.assertEqual(len(tested), auth.MAX_FAILS)
            # 40 guesses at once at one name, each from another address: the name is slowed down after MAX_FAILS
            out = at_once(lambda i: a.login("beheer", f"fout{i}", f"10.8.0.{i}")[1], 40,
                          lambda out: len(out) == 40 - auth.MAX_FAILS)
            self.assertEqual((out.count("wrong"), out.count("slow")), (auth.MAX_FAILS, 40 - auth.MAX_FAILS))
            self.assertEqual(len(tested), auth.MAX_FAILS)
            # 40 wrong own passwords at once in a session: at most MAX_FAILS tested, then the sessions end
            out = at_once(lambda i: a.verify("beheer", f"fout{i}"), 40, lambda out: len(out) == 40 - auth.MAX_FAILS)
            self.assertEqual((out.count(False), out.count("out")), (auth.MAX_FAILS - 1, 40 - auth.MAX_FAILS + 1))
            self.assertEqual(len(tested), auth.MAX_FAILS)
            self.assertIsNone(a.session(token))
            self.assertLessEqual(most[0], auth.HASH_AT_ONCE)
            self.assertEqual(most[0], auth.HASH_AT_ONCE)            # and they did run side by side
        finally:
            auth._hash = real_hash
        # a server too busy to test: "busy", 503 on the login page, and the attempt is not counted
        srv = server.make_server(0, a, ["loghi.example"], "/", secure=False)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        wait, auth.HASH_WAIT = auth.HASH_WAIT, 0.05
        gap, auth.NAME_GAP = auth.NAME_GAP, 0                # the name was slowed down by the guesses above
        for _ in range(auth.HASH_AT_ONCE):
            auth._TURNS.acquire()
        try:
            self.assertEqual(a.login("beheer", pw, "10.9.0.1"), (None, "busy"))
            self.assertNotIn("ip:10.9.0.1", a.fails)
            self.assertRaises(ValueError, a.verify, "beheer", pw)
            req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/login", method="POST",
                                         headers={"Host": "loghi.example", "Content-Type": "application/json"},
                                         data=json.dumps({"user": "beheer", "password": pw}).encode())
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req)
            self.assertEqual((e.exception.code, e.exception.headers.get("Retry-After")), (503, "5"))
            self.assertEqual(json.loads(e.exception.read())["error"], auth.BUSY)
            for _ in range(auth.HASH_AT_ONCE):
                auth._TURNS.release()
            self.assertTrue(a.login("beheer", pw, "10.9.0.2")[0])     # and once it is quiet again, the owner gets in
        finally:
            if auth._TURNS._value < auth.HASH_AT_ONCE:
                for _ in range(auth.HASH_AT_ONCE):
                    auth._TURNS.release()
            auth.HASH_WAIT, auth.NAME_GAP = wait, gap
            srv.shutdown()
            srv.server_close()

    def test_check_of_the_installation(self):
        import health
        import readqueue
        (self.models / "oud").mkdir(exist_ok=True)                      # the older format: no model.keras
        (self.models / "oud" / "config.json").write_text("{}")
        (self.models / "oud" / "charlist.txt").write_text("abc")
        server.QUEUE.data["models_dir"] = str(self.models)
        try:
            self.assertEqual(server.QUEUE.models(), ["m1", "m2"])        # not offered for reading
            code, h = self.call("/api/health?fresh=1")
            self.assertEqual(code, 200)
            self.assertTrue(h["system"]["python_ok"])
            self.assertTrue(h["settings"]["writable"])
            self.assertEqual((h["collections"]["count"], h["collections"]["missing"]), (1, []))
            self.assertEqual((h["docker"]["running"], h["docker"]["cpus"]), (True, 16))
            self.assertEqual([i["name"] for i in h["images"]], list(health.IMAGES))
            self.assertEqual([i["size"] for i in h["images"]], [10**9] * 3)
            m = h["models"]
            self.assertEqual((m["exists"], m["line_found"], m["line_missing"], m["reading"]), (True, True, [], ["m1", "m2"]))
            self.assertEqual(m["default"], "m1")
            self.assertEqual({x["name"]: x["why"] for x in m["skipped"]}, {"no_config": "config", "oud": "keras"})
            self.assertTrue(h["disks"] and all(d["free"] > 0 for d in h["disks"]))
            self.assertIn("settings", [w for d in h["disks"] for w in d["for"]])
            self.assertEqual(h["pull"]["running"], False)
            self.assertEqual(h["need"]["version"], readqueue.LOGHI_VERSION)
            # a missing line model is named file by file
            (self.models / "baseline2" / "model_best_mIoU.pth").rename(self.models / "baseline2" / "weg.pth")
            try:
                self.assertEqual(self.call("/api/health?fresh=1")[1]["models"]["line_missing"], ["model_best_mIoU.pth"])
            finally:
                (self.models / "baseline2" / "weg.pth").rename(self.models / "baseline2" / "model_best_mIoU.pth")
            # the answer is kept a short while, unless asked fresh
            server.QUEUE.data["models_dir"] = ""
            self.assertEqual(self.call("/api/health")[1]["models"]["reading"], ["m1", "m2"])
            self.assertEqual(self.call("/api/health?fresh=1")[1]["models"], dict(m, dir="", exists=False, line_found=False,
                                                                                  reading=[], skipped=[], default=None))
            server.QUEUE.data["models_dir"] = str(self.models)
            # downloading the images that are missing: one after another, counted per part
            self.assertEqual(self.call("/api/health/pull", "POST", {})[0], 400)          # all there already
            self.engine.images = {readqueue.IMG_TOOL: 5 * 10**8}
            code, p = self.call("/api/health/pull", "POST", {})
            self.assertEqual((code, p["running"]), (202, True))
            for _ in range(200):
                p = self.call("/api/health")[1]["pull"]
                if not p["running"]:
                    break
                threading.Event().wait(0.02)
            self.assertEqual((p["running"], p["error"], p["pulled"]), (False, None, [readqueue.IMG_LAYPA, readqueue.IMG_HTR]))
            self.assertEqual((p["layers"], p["done"]), (3, 3))
            self.assertTrue(all(i["size"] for i in self.call("/api/health")[1]["images"]))   # asked again after the download
            log = Path(TMP.name) / "cache" / "logs" / "images.log"
            self.assertIn("Pulling fs layer", log.read_text(encoding="utf-8"))
            # a download that fails: the page hears which image, and the rest is not tried
            self.engine.images, self.engine.pull_fails = {}, readqueue.IMG_HTR
            self.call("/api/health/pull", "POST", {})
            for _ in range(200):
                p = self.call("/api/health")[1]["pull"]
                if not p["running"]:
                    break
                threading.Event().wait(0.02)
            self.assertEqual((p["error"], p["pulled"]), (readqueue.IMG_HTR, [readqueue.IMG_LAYPA]))
            # without Docker: images unknown, and nothing to download
            self.engine.down = True
            h = self.call("/api/health?fresh=1")[1]
            self.assertEqual((h["docker"]["running"], [i["size"] for i in h["images"]]), (False, [None] * 3))
            code, r = self.call("/api/health/pull", "POST", {})
            self.assertEqual((code, r["error"]), (400, "Docker is not running."))
        finally:
            self.engine.down, self.engine.images, self.engine.pull_fails = False, None, None
            server.HEALTH.pulling.update(running=False, error=None, finished=None, pulled=[])
            import shutil
            shutil.rmtree(self.models / "oud", ignore_errors=True)
        # the page: every state has a word, and every text of the check is translated
        page = (Path(server.HERE) / "index.html").read_text(encoding="utf-8")
        for word in ('ok: "In order"', 'warn: "Look at this"', 'missing: "Missing"', 'info: "Note"'):
            self.assertIn(word, page)

    def test_queue_settings_docker_and_free_space(self):
        Q, E, B = self.queue_setup(), self.engine, server.BOOKS
        # the other settings can be saved while the models folder is still empty
        code, q = self.call("/api/queue/settings", "PUT", {"cpus": 3, "chunk": 5, "models_dir": ""})
        self.assertEqual((code, q["settings"]["cpus"], q["settings"]["models_dir"]), (200, 3, ""))
        self.assertIn("models is not set", q["problem"])
        self.assertEqual(self.call("/api/queue/settings", "PUT", {"models_dir": str(self.models / "nope")})[0], 400)
        # the free disk space is a setting, used by adding books and by the check
        old = B._min_free
        B.min_free_gb = None
        try:
            self.assertEqual(B.min_free_gb, 25)
            self.assertEqual(self.call("/api/queue/settings", "PUT", {"min_free_gb": 0})[0], 400)
            q = self.call("/api/queue/settings", "PUT", {"min_free_gb": 40})[1]
            self.assertEqual((q["settings"]["min_free_gb"], B.min_free_gb), (40, 40))
            self.assertEqual(self.call("/api/health?fresh=1")[1]["need"]["free"], 40e9)
            src = Path(TMP.name) / "vol"
            src.mkdir(exist_ok=True)
            (src / "000001.jpg").write_bytes(b"\xff\xd8")
            q = self.call("/api/queue/settings", "PUT", {"min_free_gb": 10000})[1]
            code, r = self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "vol", "path": str(src)})
            self.assertEqual(code, 400)
            self.assertIn("(10000 GB must stay free)", r["error"])
        finally:
            self.call("/api/queue/settings", "PUT", {"min_free_gb": 25})
            B.min_free_gb = old
        # Docker is part of the problem line of the queue page, asked at most every half minute
        self.queue_setup()
        E.down, Q._docker = True, (0.0, None)
        try:
            q = self.call("/api/queue")[1]
            self.assertEqual(q["problem"], "Docker is not running.")
            E.down = False
            self.assertEqual(self.call("/api/queue")[1]["problem"], "Docker is not running.")     # kept
            Q._docker = (0.0, None)
            self.assertIsNone(self.call("/api/queue")[1]["problem"])
        finally:
            E.down = False
        # what Docker itself says: not installed, no permission (Linux), not running
        import subprocess
        import types
        d = readqueue.DockerEngine()
        d.exe = str(Path(TMP.name) / "no-docker.exe")
        which, run, rsys = readqueue.shutil.which, readqueue.subprocess.run, readqueue.sys
        real_machine = readqueue.platform.machine
        try:
            readqueue.platform.machine = lambda: "x86_64"     # also on a Mac with an M processor (GitHub's macOS)
            readqueue.shutil.which = lambda name: None
            self.assertIn("not installed", d.available())
            self.assertEqual(d.info()["said"], None)
            readqueue.shutil.which = lambda name: d.exe
            answer = {"err": "permission denied while trying to connect to the Docker daemon socket"}
            readqueue.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 1, "", answer["err"])
            self.assertIn("usermod -aG docker", d.available())
            answer["err"] = "Cannot connect to the Docker daemon"
            readqueue.sys = types.SimpleNamespace(platform="linux")
            self.assertIn("systemctl start docker", d.available())
            readqueue.sys = types.SimpleNamespace(platform="win32")
            self.assertIn("Start Docker Desktop", d.available())
            self.assertIn("Start Docker Desktop", d.info()["said"])
            readqueue.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 0, "29.0.0", "")
            self.assertIsNone(d.available())
            # a Mac with an M processor: reading does not work, whatever Docker says; an Intel Mac goes on
            machine = readqueue.platform.machine
            try:
                readqueue.sys = types.SimpleNamespace(platform="darwin")
                readqueue.platform.machine = lambda: "arm64"
                self.assertIn("M processor", d.available())
                readqueue.platform.machine = lambda: "x86_64"
                self.assertIsNone(d.available())
            finally:
                readqueue.platform.machine = machine
        finally:
            readqueue.shutil.which, readqueue.subprocess.run, readqueue.sys = which, run, rsys
            readqueue.platform.machine = real_machine
        # Linux and macOS: the containers run as the own user; Windows has no user number
        seen = []
        call = readqueue.subprocess.call
        had = hasattr(readqueue.os, "getuid")
        try:
            readqueue.subprocess.call = lambda argv, **k: seen.append(argv) or 0
            readqueue.os.getuid, readqueue.os.getgid = (lambda: 1001), (lambda: 100)
            d.run("n", "img", ["-x"], ["cmd"], TMP.name, 2, Path(TMP.name) / "run.log")
            self.assertEqual(seen[-1][seen[-1].index("--user") + 1], "1001:100")
            self.assertLess(seen[-1].index("--user"), seen[-1].index("img"))
            if not had:
                del readqueue.os.getuid, readqueue.os.getgid
                d.run("n", "img", ["-x"], ["cmd"], TMP.name, 2, Path(TMP.name) / "run.log")
                self.assertNotIn("--user", seen[-1])
        finally:
            readqueue.subprocess.call = call
            if not had:
                for n in ("getuid", "getgid"):
                    if hasattr(readqueue.os, n):
                        delattr(readqueue.os, n)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "needs Pillow (pip install pillow)")
    def test_queue_reads_copies_and_again_from_the_page(self):
        Q, E = self.queue_setup(), self.engine
        book = self.make_book("kopie", 2)
        same = []
        run = E.run
        def spy(name, image, opts, cmd, work, cpus, log):
            if name.endswith("-lines"):
                same.extend(os.path.samefile(f, book / f.name) for f in Path(work).glob("*.jpg"))
            return run(name, image, opts, cmd, work, cpus, log)
        E.run = spy
        try:
            body = {"collection": "proef", "books": ["kopie"], "model": "m1"}
            self.assertEqual(self.call("/api/queue", "POST", body)[0], 201)
            Q.run_pending()
            self.assertEqual(same, [False, False])           # Loghi works on copies, never on the scans themselves
            # reading again, enlarged when the scans are small: needs Pillow, and says so
            import importlib.util
            find = readqueue.importlib.util.find_spec
            readqueue.importlib.util.find_spec = lambda name: None if name == "PIL" else find(name)
            try:
                code, r = self.call("/api/queue", "POST", dict(body, enlarge="auto"))
                self.assertEqual(code, 400)
                self.assertIn("pip install pillow", r["error"])
                self.assertEqual(self.call("/api/queue", "POST", dict(body, enlarge=1))[0], 201)    # scan size: no Pillow needed
            finally:
                readqueue.importlib.util.find_spec = find
            self.call("/api/queue/" + self.call("/api/queue")[1]["items"][-1]["id"], "DELETE")
            from PIL import Image
            for f in book.glob("*.jpg"):
                Image.new("RGB", (10, 8), "white").save(f)
            code, r = self.call("/api/queue", "POST", dict(body, enlarge="auto"))
            self.assertEqual((code, r["added"][0]["enlarge"], r["added"][0]["total"]), (201, 2, 2))   # small scans: twice
            self.assertEqual(self.call("/api/queue", "POST", dict(body, enlarge="big"))[0], 400)
        finally:
            E.run = run
            self.drop_book("kopie")

    def test_scan_names_that_cannot_be_shown(self):
        B = server.BOOKS
        old = B._min_free
        B.min_free_gb = 0
        src = Path(TMP.name) / "namen"
        src.mkdir(exist_ok=True)
        for n in ("scan (1).jpg", "scan_1.jpg", "a b.JPG", "000004.jpg"):
            (src / n).write_bytes(b"\xff\xd8" + n.encode())
        try:
            self.assertEqual(self.call("/api/books", "POST", {"collection": "proef", "kind": "folder", "book": "namen", "path": str(src)})[0], 201)
            B.run_pending()
            job = self.call("/api/jobs")[1][0]
            self.assertEqual(job["state"], "done")
            self.assertIn("2 got a name without spaces or brackets", job["message"])
            dest = self.root / "namen"
            self.assertEqual(sorted(f.name for f in dest.glob("*.*") if not f.name.startswith(".")),
                             ["000004.jpg", "a_b.jpg", "scan_1.jpg", "scan_1_2.jpg"])
            self.assertEqual((dest / "scan_1_2.jpg").read_bytes(), b"\xff\xd8scan (1).jpg")
            self.assertEqual((dest / "scan_1.jpg").read_bytes(), b"\xff\xd8scan_1.jpg")      # a good name stays
            kept = json.loads((dest / ".loghi-studio-names.json").read_text(encoding="utf-8"))["names in the copy"]
            self.assertEqual(kept, {"a_b.jpg": "a b.JPG", "scan_1_2.jpg": "scan (1).jpg"})
            self.assertEqual(sorted(f.name for f in src.iterdir()), ["000004.jpg", "a b.JPG", "scan (1).jpg", "scan_1.jpg"])
            # a scan with such a name put in a book by hand: counted, not offered, and named in the check
            (dest / "los (2).jpg").write_bytes(b"\xff\xd8")
            server._vol_cache.clear()
            vol = {v["name"]: v for v in self.call("/api/volumes?c=proef")[1]}["namen"]
            self.assertEqual((vol["scans"], vol["bad_names"]), (5, 1))
            self.assertNotIn("los (2).jpg", [s["file"] for s in self.call("/api/scans?c=proef&v=namen")[1]])
            co = self.call("/api/health?fresh=1")[1]["collections"]
            self.assertEqual(co["bad_names"], [{"title": "Proef", "scans": 1, "books": ["namen"]}])
            # a collection whose folder holds the scans itself, without book folders
            loose = Path(TMP.name) / "los"
            loose.mkdir(exist_ok=True)
            (loose / "000001.jpg").write_bytes(b"\xff\xd8")
            (loose / "000002.jpg").write_bytes(b"\xff\xd8")
            code, c = self.call("/api/collections", "POST", {"title": "Los", "root": str(loose)})
            self.assertEqual(code, 201)
            try:
                co = self.call("/api/health?fresh=1")[1]["collections"]
                self.assertEqual(co["loose_scans"], [{"title": "Los", "scans": 2}])
                self.assertEqual(self.call("/api/browse?path=" + urllib.parse.quote(str(loose)))[1]["images"], 2)
            finally:
                self.call(f"/api/collections/{c['id']}", "DELETE")
        finally:
            B.min_free_gb = old
            import shutil
            shutil.rmtree(self.root / "namen", ignore_errors=True)
            server._vol_cache.clear()

    def test_own_password_and_the_log_of_logins(self):
        import auth
        home = Path(TMP.name) / "accounts-own"
        accounts = auth.Auth(home)
        given = auth.make_password()
        accounts.set_user("Anna", "corrector", given)
        srv = server.make_server(0, accounts, ["loghi.example"], "/", secure=False)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def call(path, method="GET", body=None, cookie=None, ip="10.0.0.1"):
            h = {"Host": "loghi.example", "X-Forwarded-For": ip}
            if body is not None:
                h["Content-Type"] = "application/json"
            if cookie:
                h["Cookie"] = cookie
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=h,
                                         data=json.dumps(body).encode() if body is not None else None)
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.loads(r.read().decode("utf-8") or "null"), r.headers
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8") or "null"), e.headers

        def login(pw, ip="10.0.0.1"):
            code, _, head = call("/api/login", "POST", {"user": "anna", "password": pw}, ip=ip)
            return head["Set-Cookie"].split(";")[0] if code == 200 else code
        try:
            one, two = login(given), login(given, "10.0.0.2")
            code, me, head = call("/api/me", cookie=one)
            self.assertEqual((code, me["temp"]), (200, True))                   # still the password that was given
            self.assertEqual(head["Server"], "LoghiStudio")                     # no versions for visitors
            new = "lange wandeling langs de dijk 7"
            for body, want in (({"password": "wrong", "new": new}, 403), ({"password": given, "new": "kort"}, 400),
                               ({"password": given, "new": "  ANNA "}, 400), ({"password": given, "new": given}, 400)):
                self.assertEqual(call("/api/me/password", "POST", body, cookie=one)[0], want, body)
            self.assertEqual(call("/api/me/password", "POST", {"password": given, "new": new}, cookie=one)[0], 200)
            self.assertEqual(call("/api/me", cookie=one)[1]["temp"], False)
            self.assertEqual(call("/api/me", cookie=two)[0], 401)                # the other session ended
            self.assertEqual(login(given), 401)
            self.assertTrue(str(login(new)).startswith("ls_session="))
            self.assertEqual(accounts.accounts(), [{"name": "Anna", "role": "corrector", "asked": None, "temp": False}])
            self.assertEqual(call("/api/logout", "POST", {}, cookie=one)[0], 200)
            # five wrong own passwords in a row end the sessions, as for an admin who changes accounts
            three = login(new)
            for i in range(auth.MAX_FAILS - 1):
                self.assertEqual(call("/api/me/password", "POST", {"password": "x", "new": new + "!"}, cookie=three)[0], 403)
            self.assertEqual(call("/api/me/password", "POST", {"password": "x", "new": new + "!"}, cookie=three)[0], 401)
            self.assertEqual(call("/api/me", cookie=three)[0], 401)
            # every login, logout and change is in the log, with the address; nothing of a password
            log = (home / "logins.log").read_text(encoding="utf-8")
            rows = [l.split("\t") for l in log.splitlines()]
            whats = [r[1] for r in rows]
            for want in ("account made on the server itself", "login", "login: wrong name or password", "own password wrong",
                         "own password changed", "logout", "own password wrong too often: logged out"):
                self.assertIn(want, whats)
            self.assertIn(["login", "anna", "10.0.0.2"], [r[1:] for r in rows])
            self.assertIn(["own password changed", "Anna", "10.0.0.1"], [r[1:] for r in rows])
            self.assertNotIn(new, log)
            self.assertNotIn(given, log)
            accounts.note("a\nforged line\tx", "naam\r\n", "1.2.3.4")         # one line, whatever is typed
            self.assertEqual((home / "logins.log").read_text(encoding="utf-8").count("\n"), len(rows) + 1)
            # at LOG_MAX the log moves to logins.log.1
            old_max = auth.LOG_MAX
            auth.LOG_MAX = 10
            try:
                accounts.note("one more", "anna")
            finally:
                auth.LOG_MAX = old_max
            self.assertEqual((home / "logins.log").read_text(encoding="utf-8").count("\n"), 1)
            self.assertTrue((home / "logins.log.1").exists())
        finally:
            srv.shutdown()
            srv.server_close()
        # on the own computer the Server header still says the version
        self.assertEqual(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/version").headers["Server"],
                         "LoghiStudio/" + server.VERSION)

    def test_corrections_two_correctors_in_one_book(self):
        import corrections
        C = server.CORR
        store = Path(TMP.name) / "settings" / "corrections" / "proef" / "0001.jsonl"
        kept = store.read_bytes() if store.exists() else None
        C._claims.clear()
        try:
            store.unlink(missing_ok=True)
            C._cache.clear()
            # "next line" never hands the same line to two correctors at once
            a = C.next("proef", "0001", user="anna")
            b = C.next("proef", "0001", user="bert")
            self.assertEqual(a, {"scan": "000001", "n": 1})
            self.assertEqual(b, {"scan": "000001", "n": 2})
            self.assertEqual(C.next("proef", "0001", user="anna"), a)          # the own line, asked again
            self.assertEqual(C.next("proef", "0001", "000001", 1, user="anna"), {"scan": "000001", "n": 3})
            self.assertEqual(C.next("proef", "0001", user="bert"), a)          # anna went on: line 1 is free again
            old = corrections.CLAIM_TIME
            corrections.CLAIM_TIME = 0
            try:
                self.assertEqual(C.next("proef", "0001", user="carla"), a)     # a hand-out expires
            finally:
                corrections.CLAIM_TIME = old
            # a save that did not see the check of somebody else is refused, with who saved what
            first = C.save("proef", "0001", "000001", "l2", "ende Aeffke Claeses", "checked", "anna", seen=None)
            at = first["line"]["rev"]
            with self.assertRaises(corrections.Conflict) as cm:
                C.save("proef", "0001", "000001", "l2", "ende Affke Claeses", "checked", "bert", seen=None)
            self.assertEqual((cm.exception.entry["user"], cm.exception.entry["text"]), ("anna", "ende Aeffke Claeses"))
            self.assertEqual(C._load("proef", "0001")["000001"]["l2"]["user"], "anna")   # nothing written
            C.save("proef", "0001", "000001", "l2", "ende Aeffke Claeses!", "checked", "anna", seen=None)   # the own check
            # over the web: 409 with the facts; saving again after seeing it replaces the line
            code, r = self.call("/api/corrections", "POST", {"collection": "proef", "book": "0001", "scan": "000001",
                                                             "line": "l2", "text": "x y", "state": "checked", "seen": at})
            self.assertEqual((code, r["user"], r["text"]), (409, "anna", "ende Aeffke Claeses!"))
            code, r = self.call("/api/corrections", "POST", {"collection": "proef", "book": "0001", "scan": "000001",
                                                             "line": "l2", "text": "x y", "state": "checked", "seen": r["rev"]})
            self.assertEqual((code, r["line"]["text"], r["line"]["by"]), (201, "x y", "local"))
            # a page from before this version sends no "seen": saved as before
            self.assertEqual(self.call("/api/corrections", "POST", {"collection": "proef", "book": "0001", "scan": "000001",
                                                                    "line": "l3", "text": "z", "state": "checked"})[0], 201)
        finally:
            C._claims.clear()
            if kept is None:
                store.unlink(missing_ok=True)
            else:
                store.write_bytes(kept)
            C._cache.clear()
            C._sums.clear()

    def test_search_cache_is_json(self):
        cache = Path(TMP.name) / "cache"
        server._indexes.pop("proef", None)
        (cache / "proef.json").unlink(missing_ok=True)
        cache.mkdir(exist_ok=True)
        (cache / "proef.pkl").write_bytes(b"cos\nsystem\n(S'echo pickle ran'\ntR.")      # what an old version left
        ix = server.index_for("proef")
        ix.refresh()
        data = json.loads((cache / "proef.json").read_text(encoding="utf-8"))
        self.assertEqual((data["version"], sorted(data["vols"])), (2, ["0001"]))
        self.assertFalse((cache / "proef.pkl").exists())
        again = server.TextIndex("proef")                                     # the next start reads it
        self.assertEqual(sorted(again.vols), ["0001"])
        self.assertEqual(again.vols["0001"][2][0][0], "000001")
        again.refresh()
        self.assertEqual(again.search("Haijes")["total"], ix.search("Haijes")["total"])
        for bad in ('{"version": 2, "vols": {"0001": [1, 2, [["000001", ["a"], []]]]}}', '{"version": 2, "vols": []}',
                    '{"version": 1, "vols": {}}', "not json"):
            (cache / "proef.json").write_text(bad, encoding="utf-8")
            self.assertEqual(server.TextIndex("proef").vols, {}, bad)        # a damaged cache is made anew
        (cache / "proef.json").unlink()
        server._indexes.pop("proef", None)

    @unittest.skipUnless(importlib.util.find_spec("tools_public_export"), "only in the working copy (it reads deploy_nas.sh)")
    def test_every_module_of_the_server_goes_along(self):
        # a module that server.py imports but that is left out of the Docker image or the public copy
        # makes the server fail at its start there
        import re
        import tools_public_export
        here = Path(server.HERE)
        own = {p.stem for p in here.glob("*.py")}
        used = {m for m in re.findall(r"^\s*import (\w+)", (here / "server.py").read_text(encoding="utf-8"), re.M) if m in own}
        used |= {m for name in list(used) for m in re.findall(r"^\s*import (\w+)", (here / f"{name}.py").read_text(encoding="utf-8"), re.M)
                 if m in own}
        self.assertIn("health", used)
        docker = (here / "deploy" / "Dockerfile").read_text(encoding="utf-8")
        nas = (here / "deploy" / "deploy_nas.sh").read_text(encoding="utf-8")
        for m in sorted(used | {"server"}):
            self.assertRegex(docker, rf"COPY [^\n]*\b{m}\.py\b", m)
            self.assertRegex(nas, rf"for f in [^\n]*\b{m}\.py\b", m)
            self.assertIn(f"{m}.py", tools_public_export.FILES, m)
        for name in ("launch.py", "start_loghi_studio.bat", "stop_loghi_studio.bat", "start_loghi_studio.sh", "stop_loghi_studio.sh"):
            self.assertIn(name, tools_public_export.FILES, name)
            self.assertTrue((here / name).is_file(), name)

    def test_launch_starts_waits_and_stops(self):
        # start_loghi_studio / stop_loghi_studio: start, wait until it answers, say so; stop, also when asked twice
        import socket
        import subprocess
        import launch
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        home = Path(TMP.name) / "launch"
        env = dict(os.environ, LOGHI_STUDIO_SETTINGS=str(home / "settings"), LOGHI_STUDIO_CACHE=str(home / "cache"),
                   LOGHI_STUDIO_LANG="en", PYTHONIOENCODING="utf-8")
        env.pop("LOGHI_MODE", None)

        def run(*args):
            r = subprocess.run([sys.executable, "launch.py", *args, str(port), "--no-browser"], cwd=str(server.HERE),
                               capture_output=True, text=True, encoding="utf-8", env=env, timeout=120, stdin=subprocess.DEVNULL)
            return r.returncode, r.stdout
        try:
            code, out = run("start")
            self.assertEqual(code, 0, out)
            self.assertIn(f"Loghi-studio runs at http://127.0.0.1:{port}/", out)
            pid = json.loads(launch.pid_file(port).read_text(encoding="utf-8"))
            self.assertEqual(Path(pid["program"]), Path(server.HERE))
            self.assertEqual(launch.port_owner(port), pid["pid"])          # the process that really holds the port
            self.assertEqual(run("start"), (0, f"Loghi-studio is already running: http://127.0.0.1:{port}/\n"))
            self.assertEqual(run("status")[0], 0)
            code, out = run("stop")
            self.assertEqual((code, out), (0, "Stopping Loghi-studio…\nLoghi-studio has stopped.\n"))
            self.assertFalse(launch.port_in_use(port))
            self.assertFalse(launch.pid_file(port).exists())
            self.assertEqual(run("stop"), (0, f"Loghi-studio is not running (port {port}).\n"))
            self.assertEqual(run("status")[0], 1)
            # a server that fails at its start: the reason is shown instead of an empty browser page
            env["LOGHI_MODE"], env["LOGHI_HOSTS"] = "server", ""
            code, out = run("start")
            self.assertEqual(code, 1)
            self.assertIn("Loghi-studio did not start. What it said", out)
            self.assertIn("Server mode needs LOGHI_HOSTS", out)
            # what the server said is kept: every start adds to cache/server.err, after a line with the time
            err = (home / "cache" / "server.err").read_text(encoding="utf-8")
            self.assertEqual(err.count("=== "), 2)
            self.assertIn("Server mode needs LOGHI_HOSTS", err)
            code, out = run("start")
            self.assertEqual(out.count("Server mode needs LOGHI_HOSTS"), 1)       # only what this start said
            self.assertEqual((home / "cache" / "server.err").read_text(encoding="utf-8").count("=== "), 3)
        finally:
            if launch.is_loghi(port):
                launch.call(port, "/api/shutdown", {"force": True})

    def test_launch_never_ends_another_program(self):
        # an old pid file can name a process number that another program has by now: it is never ended
        import socket
        import subprocess
        import launch
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            launch.pid_file(port).write_text(json.dumps({"pid": other.pid, "program": str(server.HERE)}), encoding="utf-8")
            self.assertFalse(launch._end(port))
            self.assertIsNone(other.poll())                     # still running
            with socket.socket() as holder:                     # also not while some program holds the port
                holder.bind(("127.0.0.1", port))
                holder.listen()
                self.assertFalse(launch._end(port))
                self.assertIsNone(other.poll())
        finally:
            other.kill()
            other.wait()
            launch.pid_file(port).unlink(missing_ok=True)

    def test_check_round_two(self):
        import re
        import auth
        import launch
        # every tab of the page can be opened (the tab My password was not in TABS)
        page = (server.HERE / "index.html").read_text(encoding="utf-8")
        tabs = set(re.findall(r'<button role="tab"[^>]* id="tab-([a-z]+)"', page))
        self.assertIn("mypw", tabs)
        listed = set(re.search(r"const TABS = \[([^\]]*)\]", page).group(1).replace('"', "").replace(" ", "").split(","))
        self.assertTrue(tabs and tabs <= listed, tabs - listed)
        # stop asks the server itself: its 409 while reading is asked about, never forced by itself
        sent = []

        def fake_call(port, path, body=None, timeout=3):
            sent.append(body)
            if path == "/api/shutdown" and not (body or {}).get("force"):
                return {"error": "reading", "reading": "0002 (proef)", "status": 409}
            return {"ok": True}
        saved = launch.is_loghi, launch.call, launch.port_in_use
        try:
            launch.is_loghi, launch.call, launch.port_in_use = (lambda p: True), fake_call, (lambda p: False)
            self.assertEqual(launch.stop(1, answer=lambda q: False), 1)
            self.assertEqual(sent, [{}])                                    # no force without a yes
            sent.clear()
            self.assertEqual(launch.stop(1, answer=lambda q: True), 0)
            self.assertEqual(sent, [{}, {"force": True}])
        finally:
            launch.is_loghi, launch.call, launch.port_in_use = saved
        # a start finds another copy on the port and says so, instead of opening the old one
        saved = launch.is_loghi
        launch.pid_file(1).write_text(json.dumps({"pid": 1, "program": str(Path(TMP.name) / "elders")}), encoding="utf-8")
        try:
            launch.is_loghi = lambda p: True
            self.assertEqual(launch.start(1, browser=False), 1)
        finally:
            launch.is_loghi = saved
            launch.pid_file(1).unlink(missing_ok=True)
        # a corrections file whose last line was torn inside a letter: the book still opens and saves
        C = server.CORR
        store = Path(TMP.name) / "settings" / "corrections" / "proef" / "0001.jsonl"
        kept = store.read_bytes() if store.exists() else None
        try:
            store.parent.mkdir(parents=True, exist_ok=True)
            store.write_bytes('{"scan": "000001", "line": "l1", "state": "checked", "text": "Aeffk'.encode() + "é".encode()[:1])
            C._cache.clear()
            self.assertEqual(C._load("proef", "0001"), {})
            C.save("proef", "0001", "000001", "l2", "ende", "checked", "anna")
            self.assertEqual(list(C._load("proef", "0001")["000001"]), ["l2"])
            # a viewer gets a line, but claims none; correctors are handed different lines
            C._claims.clear()
            C.next("proef", "0001", user=None)
            self.assertEqual(C._claims, {})
            got = []
            threads = [threading.Thread(target=lambda u=u: got.append(C.next("proef", "0001", user=u))) for u in ("a", "b")]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            self.assertTrue(all(got))
            self.assertEqual(len({(g["scan"], g["n"]) for g in got}), 2)
        finally:
            C._claims.clear()
            if kept is None:
                store.unlink(missing_ok=True)
            else:
                store.write_bytes(kept)
            C._cache.clear()
        # an own password must be text of a sane length
        a = auth.Auth(Path(TMP.name) / "accounts-round2")
        a.set_user("Bert", "corrector", "begin wachtwoord 1")
        for bad in (12345678901234567890, "x" * (auth.MAX_LENGTH + 1)):
            with self.assertRaises(ValueError):
                a.change_own("Bert", "begin wachtwoord 1", bad)
        # an address that waits is written to logins.log once per pause, not once per attempt
        for i in range(auth.MAX_FAILS + 30):
            a.login("bert", "fout", "10.9.9.9")
        whats = [l.split("\t")[1] for l in (a.file.parent / "logins.log").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(whats.count("login: address waits"), 1)
        # the public copy: .bat files with CRLF, .sh files executable (the export tool is only in the working copy)
        if importlib.util.find_spec("tools_public_export") is None:
            return
        out = Path(TMP.name) / "public-round2"
        import tools_public_export
        saved_argv = sys.argv
        try:
            sys.argv = ["tools_public_export.py", str(out)]
            tools_public_export.main()
        finally:
            sys.argv = saved_argv
        bat = (out / "start_loghi_studio.bat").read_bytes()
        self.assertEqual(bat.count(b"\r\n"), bat.count(b"\n"))
        self.assertNotIn(b"\r\r", bat)

    def test_install_pillow_from_the_page(self):
        import subprocess
        import health
        asked, answer = [], {"code": 0, "err": ""}
        run = health.subprocess.run
        try:
            health.subprocess.run = lambda argv, **k: asked.append(argv) or subprocess.CompletedProcess(argv, answer["code"], "", answer["err"])
            code, r = self.call("/api/health/pillow", "POST", {})
            self.assertEqual(code, 200, r)
            self.assertEqual(asked[-1][:5], [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"])
            self.assertEqual(asked[-1][-1], "pillow")
            self.assertIn("--upgrade", asked[-1])          # the same button brings Pillow up to date
            answer.update(code=1, err="error: externally-managed-environment")
            code, r = self.call("/api/health/pillow", "POST", {})
            self.assertEqual(code, 400)
            self.assertIn("sudo apt install python3-pil", r["error"])
            answer.update(err="/usr/bin/python3: No module named pip")
            self.assertIn("pip is not installed", self.call("/api/health/pillow", "POST", {})[1]["error"])
            answer.update(err="network down")
            self.assertIn("python -m pip install pillow", self.call("/api/health/pillow", "POST", {})[1]["error"])
            answer.update(err="ERROR: Could not install packages due to an OSError: [WinError 5] Access is denied: '_imaging.pyd'")
            self.assertIn("python -m pip install --upgrade pillow", self.call("/api/health/pillow", "POST", {})[1]["error"])
            self.assertFalse(server.HEALTH.installing)          # free again after every attempt
        finally:
            health.subprocess.run = run
        # the page says on Home that Pillow is recommended, and offers the button in Check
        page = (server.HERE / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="check-pillow-go"', page)
        self.assertIn("if (!h.system.pillow) said.push(", page)

    def test_update_looks_checks_and_puts_in_place(self):
        """A new version: asked at GitHub at most once a day, its ZIP file checked, the files replaced with a backup,
        and the earlier version put back when the new one does not start."""
        import datetime
        import hashlib
        import io
        import shutil
        import types
        import zipfile
        import update
        self.assertTrue(update.newer("v1.2.0", "1.1.0"))
        self.assertTrue(update.newer("1.10.0", "1.9.3"))
        self.assertTrue(update.newer("1.0.0", "1.0.0-beta"))
        for a, b in (("1.1.0", "1.1.0"), ("1.0.0", "1.1.0"), ("nonsense", "1.1.0"), (None, "1.1.0")):
            self.assertFalse(update.newer(a, b), (a, b))
        self.assertEqual(update.python_end((3, 10), datetime.date(2026, 12, 19)), "2026-10")
        self.assertIsNone(update.python_end((3, 10), datetime.date(2026, 10, 20)))
        self.assertIsNone(update.python_end((3, 14), datetime.date(2026, 12, 19)))
        self.assertIsNone(update.python_end((3, 99), datetime.date(2040, 1, 1)))

        def make_zip(version, files=None, leave_out=(), prefix=None):
            prefix = f"loghi-studio-{version}/" if prefix is None else prefix
            content = {"server.py": f'import os\nVERSION = "{version}"\n', "index.html": f"page {version}", "launch.py": "new launch",
                       "update.py": "new update", "lang/translations.json": "{}", "brand_new.py": "x = 1"}
            content.update(files or {})
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for name, text in content.items():
                    if name not in leave_out:
                        z.writestr(prefix + name, text)
            return buf.getvalue()

        def release(version, data):
            return {"tag_name": "v" + version, "html_url": f"https://github.com/x/y/releases/tag/v{version}", "body": "What is **new**",
                    "published_at": "2026-12-19T10:00:00Z",
                    "assets": [{"name": f"loghi-studio-{version}.zip", "state": "uploaded", "size": len(data),
                                "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                                "browser_download_url": f"{update.DOWNLOADS}v{version}/loghi-studio-{version}.zip"}]}

        home = Path(TMP.name) / "update_trial"
        shutil.rmtree(home, ignore_errors=True)
        prog = home / "program"
        old = {"server.py": 'VERSION = "1.0.0"\n', "index.html": "page old", "launch.py": "old launch", "update.py": "old update",
               "lang/translations.json": "old", "old_only.py": "never part of a release", "settings/collections.json": "mine",
               "training/lines.txt": "mine too"}
        for name, text in old.items():
            (prog / name).parent.mkdir(parents=True, exist_ok=True)
            (prog / name).write_text(text, encoding="utf-8")

        def now(name):
            return (prog / name).read_text(encoding="utf-8")

        srv = types.SimpleNamespace(HERE=prog, CACHE_DIR=prog / "cache", VERSION="1.0.0")
        net = {"down": False, "release": release("9.9.9", make_zip("9.9.9")), "data": make_zip("9.9.9"), "asked": [], "from": [],
               "pillow needs": ">=3.10"}

        def fake_fetch(url, version="", **k):
            net["asked"].append(url)
            if net["down"]:
                raise OSError("no network")
            return json.dumps(net["release"] if url == update.LATEST else {"info": {"version": "99.0.0", "requires_python": net["pillow needs"]}}).encode()

        def fake_download(url, target, progress=None, version="", **k):
            net["from"].append(url)
            Path(target).write_bytes(net["data"])
            if progress:
                progress(len(net["data"]))

        def github():
            return net["asked"].count(update.LATEST)

        U = update.Updater(srv, fake_fetch, fake_download)
        started = []
        U.restart = started.append

        def run(expect):
            U.start()
            end = time.time() + 20
            while time.time() < end and not (started if expect == "restarting" else U.job["state"] == "failed"):
                time.sleep(0.02)
            self.assertEqual(U.job["state"], expect, U.job)

        # looking: nothing is asked without look; with look once a day; fresh asks now; no network keeps what was known
        st = U.status()
        self.assertEqual((st["latest"], st["newer"], st["can"], github()), (None, False, False, 0))
        self.assertRaises(ValueError, U.start)
        st = U.status(look=True)
        self.assertEqual((st["current"], st["latest"], st["newer"], st["can"], st["blocked"], github()), ("1.0.0", "9.9.9", True, True, None, 1))
        self.assertEqual((st["notes"], st["error"]), ("What is **new**", None))
        self.assertEqual((U.status(look=True)["latest"], github()), ("9.9.9", 1))
        self.assertEqual((U.status(fresh=True)["latest"], github()), ("9.9.9", 2))
        net["down"] = True
        st = U.status(fresh=True)
        self.assertEqual((st["latest"], st["newer"], github()), ("9.9.9", True, 3))
        self.assertIn("could not be asked", st["error"])
        U.status(look=True)
        self.assertEqual(github(), 3)                           # not again at once after it did not work
        net["down"] = False
        self.assertIsNone(U.status(fresh=True)["error"])
        self.assertEqual((update.python_fits(">=3.11", (3, 10)), update.python_fits(">=3.11", (3, 11)), update.python_fits(None), update.python_fits(">=3.9, <4")),
                         (False, True, True, True))
        if st["pillow"]["have"]:
            self.assertEqual((st["pillow"]["latest"], st["pillow"]["newer"]), ("99.0.0", True))
            net["pillow needs"] = ">=3.99"                      # a Pillow for a newer Python than this one is not offered
            self.assertEqual(U.status(fresh=True)["pillow"]["newer"], False)
            net["pillow needs"] = ">=3.10"
        # where it is not done: a working copy made with git; and not while Loghi reads
        (prog / ".git").mkdir()
        self.assertEqual((U.status()["blocked"], U.status()["can"]), ("git", False))
        with self.assertRaises(ValueError) as e:
            U.start()
        self.assertIn("git pull", str(e.exception))
        (prog / ".git").rmdir()
        with self.assertRaises(ValueError) as e:
            U.start("Loghi is reading book 0001 (proef) now.")
        self.assertIn("is reading", str(e.exception))
        # a ZIP file that is not what the release named, or that could write outside the program: nothing changes
        good = make_zip("9.9.9")
        (home / "t.zip").write_bytes(good)
        update.check_zip(home / "t.zip", "9.9.9", len(good), "sha256:" + hashlib.sha256(good).hexdigest())
        self.assertRaisesRegex(ValueError, "whole", update.check_zip, home / "t.zip", "9.9.9", len(good) + 1)
        self.assertRaisesRegex(ValueError, "checksum", update.check_zip, home / "t.zip", "9.9.9", None, "sha256:" + "0" * 64)
        self.assertRaisesRegex(ValueError, "checksum", update.check_zip, home / "t.zip", "9.9.9", None, "md5:abc")
        self.assertRaisesRegex(ValueError, "another version", update.check_zip, home / "t.zip", "9.9.8")
        for bad in (b"this is no zip file", make_zip("9.9.9", leave_out=("update.py",)), make_zip("9.9.9", {"../evil.txt": "x"}),
                    make_zip("9.9.9", {"sub/../../evil.txt": "x"}), make_zip("9.9.9", {"settings/collections.json": "theirs"}),
                    make_zip("9.9.9", {"Cache/x.json": "x"}), make_zip("9.9.9", {"C:/evil.txt": "x"}),
                    make_zip("9.9.9", {"/evil.txt": "x", "../evil.txt": "x"}, prefix="")):
            (home / "t.zip").write_bytes(bad)
            self.assertRaisesRegex(ValueError, "not a ZIP file of Loghi-studio", update.check_zip, home / "t.zip", "9.9.9")
            net["data"] = bad
            net["release"] = release("9.9.9", bad)
            U.status(fresh=True)
            run("failed")
            self.assertIn("Nothing was changed", U.job["error"])
        net["data"], net["release"] = good, release("9.9.9", make_zip("9.9.9", {"index.html": "another file"}))
        U.status(fresh=True)
        run("failed")                                           # not the file the release named
        net["release"] = release("9.9.9", good)
        net["release"]["assets"][0]["browser_download_url"] = "https://elsewhere.example/loghi-studio-9.9.9.zip"
        U.status(fresh=True)
        run("failed")
        self.assertIn("not at the place of the releases", U.job["error"])
        self.assertEqual({n: now(n) for n in old}, old)         # after all of this the program is as it was
        self.assertFalse(started)
        self.assertFalse(list(prog.glob("*.new")) + list(prog.glob("brand_new.py")))
        # the real thing: files replaced, the earlier ones in the backup, settings and training untouched
        net["release"] = release("9.9.9", good)
        U.status(fresh=True)
        # a file that cannot be replaced half-way (in use): what was replaced before it is put back
        real_put, puts = update.put, []

        def stuck(src, dst):
            puts.append(dst)
            if len(puts) == 3:
                raise PermissionError("in use")
            real_put(src, dst)

        update.put = stuck
        try:
            run("failed")
        finally:
            update.put = real_put
        self.assertGreater(len(puts), 3)
        self.assertIn("update.log", U.job["error"])
        self.assertEqual({n: now(n) for n in old}, old)
        self.assertFalse(list(prog.rglob("*.new")) + list(prog.glob("brand_new.py")))
        run("restarting")
        backup = Path(started.pop())
        self.assertEqual(net["from"][-1], f"{update.DOWNLOADS}v9.9.9/loghi-studio-9.9.9.zip")
        self.assertIn('VERSION = "9.9.9"', now("server.py"))
        self.assertEqual((now("index.html"), now("brand_new.py"), now("lang/translations.json")), ("page 9.9.9", "x = 1", "{}"))
        self.assertEqual((now("settings/collections.json"), now("training/lines.txt"), now("old_only.py")),
                         ("mine", "mine too", "never part of a release"))
        self.assertEqual(((backup / "server.py").read_text(), (backup / "update.py").read_text()), ('VERSION = "1.0.0"\n', "old update"))
        m = json.loads((backup / update.MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual((m["from"], m["to"], m["added"], m["removed"], len(m["replaced"])), ("1.0.0", "9.9.9", ["brand_new.py"], [], 5))
        self.assertFalse(list(prog.rglob("*.new")) + list((prog / "cache" / "update").glob("*.zip")))
        self.assertFalse((prog / "cache" / "update" / "new").exists())
        # the next version no longer has brand_new.py: it goes to the backup; a file that never was in a release stays
        srv.VERSION = "9.9.9"
        ten = make_zip("10.0.0", leave_out=("brand_new.py",))
        net["data"], net["release"] = ten, release("10.0.0", ten)
        self.assertEqual(U.status(fresh=True)["latest"], "10.0.0")
        self.assertRaisesRegex(ValueError, "running already", U.start)       # the first one still waits for its restart
        U.job["state"] = None                                   # in real life the server has started again by now
        run("restarting")
        backup = Path(started.pop())
        m = json.loads((backup / update.MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual((m["removed"], m["added"]), (["brand_new.py"], []))
        self.assertFalse((prog / "brand_new.py").exists())
        self.assertEqual((now("index.html"), now("old_only.py")), ("page 10.0.0", "never part of a release"))
        # the helper after the stop: the new version answers
        calls = []
        r = update.finish(prog, 1, backup, wait=0, start=lambda: calls.append("start"), stop=lambda: calls.append("stop"),
                          version=lambda: "10.0.0", in_use=lambda: False)
        self.assertEqual((r["ok"], r["runs"], calls, now("index.html")), (True, "10.0.0", ["start"], "page 10.0.0"))
        srv.VERSION = "10.0.0"
        res = U.status()["result"]
        self.assertEqual((res["ok"], res["from"], res["to"]), (True, "9.9.9", "10.0.0"))
        # the new version does not come up: the earlier files are put back and the earlier version is started
        calls.clear()
        r = update.finish(prog, 1, backup, wait=0, start=lambda: calls.append("start"), stop=lambda: calls.append("stop"),
                          version=lambda: "9.9.9" if '"9.9.9"' in now("server.py") else None, in_use=lambda: False)
        self.assertEqual((r["ok"], r["error"], r["runs"], calls), (False, "start", "9.9.9", ["start", "stop", "start"]))
        self.assertEqual((now("index.html"), now("brand_new.py"), now("settings/collections.json")), ("page 9.9.9", "x = 1", "mine"))
        self.assertFalse(U.status()["result"]["ok"])
        # the server did not stop: nothing is started, and the earlier files are put back
        (home / "ten.zip").write_bytes(ten)
        backup = home / "backup-again"
        update.install(home / "ten.zip", prog, backup, "9.9.9", "10.0.0", home / "staging", m["files"] + ["brand_new.py"])
        self.assertEqual((now("index.html"), (prog / "brand_new.py").exists()), ("page 10.0.0", False))
        calls.clear()
        r = update.finish(prog, 1, backup, wait=0, start=lambda: calls.append("start"), stop=lambda: calls.append("stop"),
                          version=lambda: "9.9.9", in_use=lambda: True)
        self.assertEqual((r["ok"], r["error"], calls, now("index.html"), now("brand_new.py")), (False, "stop", [], "page 9.9.9", "x = 1"))
        # the helper runs on its own, from the backup folder, without the other modules of Loghi-studio
        text = (Path(server.HERE) / "update.py").read_text(encoding="utf-8")
        own = {p.stem for p in Path(server.HERE).glob("*.py")}
        import re
        self.assertFalse(own & set(re.findall(r"^\s*(?:import|from) (\w+)", text, re.M)))
        shutil.rmtree(home)
        # through the server: nothing goes out without look; never from a working copy made with git; the page has the button
        U2, asked = server.UPDATE, []
        real = (U2.fetch, U2.here)
        fake_here = Path(TMP.name) / "update_git"
        (fake_here / ".git").mkdir(parents=True, exist_ok=True)
        try:
            U2.fetch = lambda url, version="", **k: asked.append(url) or json.dumps(release("99.0.0", b"x") if url == update.LATEST else {"info": {"version": "1.0"}}).encode()
            U2.here = fake_here
            code, st = self.call("/api/update")
            self.assertEqual((code, st["current"], st["newer"], asked), (200, server.VERSION, False, []))
            code, st = self.call("/api/update?look=1")
            self.assertEqual((st["latest"], st["newer"], st["blocked"], st["can"]), ("99.0.0", True, "git", False))
            self.assertEqual(asked[0], update.LATEST)
            code, r = self.call("/api/update", "POST", {})
            self.assertEqual(code, 400)
            self.assertIn("git pull", r["error"])
        finally:
            U2.fetch, U2.here = real
            shutil.rmtree(U2.dir, ignore_errors=True)
        self.assertIn("python_end", self.call("/api/health?fresh=1")[1]["system"])
        page = (server.HERE / "index.html").read_text(encoding="utf-8")
        for piece in ('id="cu-go"', 'id="cu-look"', 'loadUpdate(updTo ? "" : "look")', "if (u && u.newer) said.push("):
            self.assertIn(piece, page)

    def test_print_sheet_is_in_the_page(self):
        page = (server.HERE / "index.html").read_text(encoding="utf-8")
        # the button opens the panel; the sheet is a direct child of body and only shown on paper while printing
        self.assertIn('id="print-open" aria-expanded="false" aria-controls="print-bar"', page)
        self.assertIn('\n<div id="sheet"></div>\n<script>', page)
        self.assertIn("body.printing > :not(#sheet) { display: none !important; }", page)
        # the warning that Loghi's text is only a pointer, and "own use only" for private scans, are on every sheet
        js = page[page.index("async function makeSheet"):page.index('window.addEventListener("afterprint"')]
        self.assertIn("A find only counts after it has been read on the scan itself.", js)
        self.assertIn("col.private ?", js)
        self.assertIn("This scan is for own use only.", js)

    def test_launch_offers_the_settings_of_an_earlier_copy(self):
        import launch
        root = Path(TMP.name) / "copies"
        old, new = root / "loghi-studio-0.8.0", root / "loghi-studio-1.0.0"
        for d in (old, new, root / "other"):
            d.mkdir(parents=True)
        (old / "server.py").write_text("")
        (new / "server.py").write_text("")
        (old / "settings" / "corrections" / "bildt").mkdir(parents=True)
        (old / "settings" / "collections.json").write_text(json.dumps({"collections": [{"id": "bildt"}, {"id": "x"}]}))
        (old / "settings" / "corrections" / "bildt" / "0001.jsonl").write_text("{}\n")
        self.assertEqual(launch.earlier_copies(new), [old])
        self.assertEqual(launch.describe(old), (2, 1))
        asked = []
        self.assertFalse(launch.take_over_settings(new, answer=lambda q: asked.append(q) or False, env={}))
        self.assertEqual((len(asked), (new / "settings").exists()), (1, False))
        self.assertFalse(launch.take_over_settings(new, answer=lambda q: True, env={"LOGHI_STUDIO_SETTINGS": "x"}))
        self.assertTrue(launch.take_over_settings(new, answer=lambda q: True, env={}))
        self.assertEqual((new / "settings" / "corrections" / "bildt" / "0001.jsonl").read_text(), "{}\n")
        self.assertTrue((old / "settings" / "collections.json").exists())        # the earlier copy is not changed
        self.assertFalse(launch.take_over_settings(new, answer=lambda q: True, env={}))   # it has settings now

    def test_shutdown_on_request(self):
        stopped, real = [], server._exit
        server._exit = stopped.append
        item = {"id": "x1", "collection": "proef", "book": "0002", "state": "running"}
        try:
            server.QUEUE.data["items"].append(item)
            code, r = self.call("/api/shutdown", "POST", {})
            self.assertEqual((code, r["reading"]), (409, "0002 (proef)"))
            self.assertEqual(stopped, [])
            server.QUEUE.data["items"].remove(item)
            self.assertEqual(self.call("/api/shutdown", "POST", {})[0], 202)
            for _ in range(100):
                if stopped:
                    break
                threading.Event().wait(0.05)
            self.assertEqual(stopped, [0])
            self.assertTrue(server.CORR.lock.acquire(timeout=5))          # the locks were given back
            server.CORR.lock.release()
        finally:
            server._exit = real
            if item in server.QUEUE.data["items"]:
                server.QUEUE.data["items"].remove(item)

    def test_damaged_file_gives_a_plain_answer(self):
        bad = self.root / "0002" / "page" / "000001.xml"
        bad.write_text("<PcGts><Page", encoding="utf-8")
        try:
            self.assertEqual(self.call("/api/page?c=proef&v=0002&s=000001"), (500, {"error": "Something went wrong on the server."}))
        finally:
            bad.unlink()
        self.assertEqual(self.call("/api/hits?c=proef&v=0001&limit=abc"), (400, {"error": "The request is not valid."}))

    def test_gedcom_leaves_out_people_who_may_be_alive(self):
        import tools_gedcom_names as g
        ged, out = Path(TMP.name) / "t.ged", Path(TMP.name) / "t.json"
        ged.write_text("0 HEAD\n0 @I1@ INDI\n1 NAME Jan /Haijes/\n1 BIRT\n2 DATE 1610\n1 FAMS @F1@\n"
                       "0 @I2@ INDI\n1 NAME Piet /Jansen/\n1 BIRT\n2 DATE 12 MAR 1990\n1 FAMC @F1@\n"
                       "0 @I3@ INDI\n1 NAME Klaas /Jansen/\n1 DEAT Y\n1 FAMC @F1@\n"
                       "0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I2@\n1 CHIL @I3@\n0 TRLR\n", encoding="utf-8")
        g.main(str(ged), str(out))
        people = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([p["name"] for p in people], ["Jan Haijes", "Klaas Jansen"])
        self.assertEqual(people[0]["relatives"], ["Klaas Jansen"])
        g.main(str(ged), str(out), everybody=True)
        self.assertEqual(len(json.loads(out.read_text(encoding="utf-8"))), 3)

    def test_accounts_roles_to_look_as_and_forgotten_passwords(self):
        import auth
        accounts = auth.Auth(Path(TMP.name) / "accounts3")
        pw = auth.make_password()
        accounts.set_user("Beheer", "admin", pw)
        srv = server.make_server(0, accounts, ["loghi.example"], "/", secure=False)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def call(path, body=None, cookie=None):
            h = {"Host": "loghi.example"}
            if body is not None:
                h["Content-Type"] = "application/json"
            if cookie:
                h["Cookie"] = cookie
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if body is not None else "GET", headers=h,
                                         data=json.dumps(body).encode() if body is not None else None)
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.loads(r.read().decode("utf-8")), r.headers
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8")), e.headers
        try:
            admin = call("/api/login", {"user": "beheer", "password": pw})[2]["Set-Cookie"].split(";")[0]
            self.assertEqual(call("/api/me", cookie=admin)[1], {"user": "Beheer", "role": "admin", "real": "admin", "temp": True,
                                                            "mode": "server"})
            self.assertEqual([a["name"] for a in call("/api/accounts", cookie=admin)[1]["accounts"]], ["Beheer"])
            # a new account: the own password is asked again, the new password is given once
            new = {"action": "create", "name": "Jantje", "role": "corrector"}
            self.assertEqual(call("/api/accounts", dict(new, password="wrong-wrong-wrong"), admin)[0], 403)
            code, r, _ = call("/api/accounts", dict(new, password=pw), admin)
            self.assertEqual((code, [a["role"] for a in r["accounts"]]), (201, ["admin", "corrector"]))
            pw2 = r["password"]
            self.assertNotIn(pw2, accounts.file.read_text(encoding="utf-8"))
            self.assertEqual(call("/api/accounts", dict(new, password=pw), admin)[0], 400)          # the name is taken
            self.assertEqual(call("/api/accounts", {"action": "create", "name": "x/..", "role": "viewer", "password": pw}, admin)[0], 400)
            jan = call("/api/login", {"user": "jantje", "password": pw2})[2]["Set-Cookie"].split(";")[0]
            self.assertEqual(call("/api/accounts", cookie=jan)[0], 403)                             # not for a corrector
            self.assertEqual(call("/api/accounts", {"action": "remove", "name": "Beheer", "password": pw2}, jan)[0], 403)
            # look as a lower role: the server holds to it, and upwards is refused
            self.assertEqual(call("/api/me/role", {"role": "admin"}, jan)[0], 400)
            self.assertEqual(call("/api/me/role", {"role": "viewer"}, jan)[1]["role"], "viewer")
            self.assertEqual(call("/api/corrections", {"collection": "proef", "book": "0001", "scan": "000001", "line": "l1",
                                                       "text": "x", "state": "checked"}, jan)[0], 403)
            self.assertEqual(call("/api/me/role", {"role": "viewer"}, admin)[1], {"user": "Beheer", "role": "viewer", "real": "admin", "temp": True,
                                                                                  "mode": "server"})
            self.assertEqual(call("/api/accounts", cookie=admin)[0], 403)
            self.assertEqual(call("/api/accounts", {"action": "role", "name": "Jantje", "role": "admin", "password": pw}, admin)[0], 403)
            self.assertEqual(call("/api/me/role", {"role": "admin"}, admin)[1]["role"], "admin")
            # the only admin stays admin and stays; nobody changes or removes himself
            self.assertEqual(call("/api/accounts", {"action": "role", "name": "Beheer", "role": "viewer", "password": pw}, admin)[0], 400)
            self.assertEqual(call("/api/accounts", {"action": "remove", "name": "Beheer", "password": pw}, admin)[0], 400)
            self.assertRaises(ValueError, accounts.remove, "beheer")
            self.assertRaises(ValueError, accounts.set_role, "beheer", "viewer")
            # forgot the password: the same answer for a name that exists and one that does not; the admin sees who asked
            self.assertEqual(call("/api/forgot", {"user": "jantje"})[:2], (200, {"ok": True}))
            self.assertEqual(call("/api/forgot", {"user": "nobody"})[:2], (200, {"ok": True}))
            asked = {a["name"]: a["asked"] for a in call("/api/accounts", cookie=admin)[1]["accounts"]}
            self.assertTrue(asked["Jantje"] and not asked["Beheer"])
            code, r, _ = call("/api/accounts", {"action": "password", "name": "jantje", "password": pw}, admin)
            pw3 = r["password"]
            self.assertTrue(code == 200 and pw3 != pw2 and not [a for a in r["accounts"] if a["asked"]])
            self.assertEqual(call("/api/me", cookie=jan)[0], 401)                                   # the old session ended
            self.assertEqual(call("/api/login", {"user": "jantje", "password": pw2})[0], 401)
            self.assertEqual(call("/api/login", {"user": "jantje", "password": pw3})[0], 200)
            # role and removal
            self.assertEqual(call("/api/accounts", {"action": "role", "name": "Jantje", "role": "viewer", "password": pw}, admin)[0], 200)
            self.assertEqual(call("/api/accounts", {"action": "remove", "name": "Jantje", "password": pw}, admin)[1]["accounts"],
                             [{"name": "Beheer", "role": "admin", "asked": None, "temp": True}])
            self.assertEqual(call("/api/login", {"user": "jantje", "password": pw3})[0], 401)
            # a session of a removed account does not come back when an account with the same name is made again
            code, r, _ = call("/api/accounts", {"action": "create", "name": "Wim", "role": "viewer", "password": pw}, admin)
            wim = call("/api/login", {"user": "wim", "password": r["password"]})[2]["Set-Cookie"].split(";")[0]
            call("/api/accounts", {"action": "remove", "name": "Wim", "password": pw}, admin)
            call("/api/accounts", {"action": "create", "name": "wim", "role": "admin", "password": pw}, admin)
            self.assertEqual(call("/api/me", cookie=wim)[0], 401)
            # an admin lowered while a request is under way: checked again under the lock
            self.assertRaises(PermissionError, accounts.create, "Sluiper", "admin", by="Jantje-weg")
            # an admin who gives himself a new password stays logged in to read it
            code, r, _ = call("/api/accounts", {"action": "password", "name": "Beheer", "password": pw}, admin)
            self.assertEqual((code, call("/api/me", cookie=admin)[0]), (200, 200))
            self.assertEqual(call("/api/login", {"user": "beheer", "password": pw})[0], 401)
            self.assertEqual(call("/api/login", {"user": "beheer", "password": r["password"]})[0], 200)
            pw = r["password"]
            # names that differ only in spaces, dots or dashes count as the same
            self.assertEqual(call("/api/accounts", {"action": "create", "name": "Jan Smit", "role": "viewer", "password": pw}, admin)[0], 201)
            for near in ("Jan.Smit", "jan  smit", "Jan-Smit"):
                self.assertEqual(call("/api/accounts", {"action": "create", "name": near, "role": "viewer", "password": pw}, admin)[0], 400)
            # a request for a new password can be ignored: the account keeps its password and its sessions
            call("/api/forgot", {"user": "jan smit"})
            self.assertTrue([a for a in call("/api/accounts", cookie=admin)[1]["accounts"] if a["asked"]])
            code, r, _ = call("/api/accounts", {"action": "ignore", "name": "Jan Smit", "password": pw}, admin)
            self.assertEqual((code, [a["asked"] for a in r["accounts"]]), (200, [None, None, None]))
            # five wrong own passwords in a row end the session; the address can still log in
            codes = [call("/api/accounts", {"action": "remove", "name": "Jan Smit", "password": "wrong-wrong-wrong"}, admin)[0] for _ in range(5)]
            self.assertEqual(codes, [403, 403, 403, 403, 401])
            self.assertEqual(call("/api/me", cookie=admin)[0], 401)
            self.assertEqual(call("/api/login", {"user": "beheer", "password": pw})[0], 200)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(self.call("/api/accounts")[0], 403)             # the own computer has no accounts

    def test_server_mode_really_starts(self):
        # the program itself, started as on a server: the other tests build the server by hand and so missed
        # a mistake in main() once (22 Nov 2026: the site answered 502 after a roll-out)
        import auth
        import socket
        import subprocess
        import sys
        home = Path(TMP.name) / "started"
        auth.Auth(home / "settings").set_user("kijker", "viewer", auth.make_password())
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, LOGHI_MODE="server", LOGHI_HOSTS="start.example", LOGHI_INSECURE="1",
                   LOGHI_STUDIO_SETTINGS=str(home / "settings"), LOGHI_STUDIO_CACHE=str(home / "cache"),
                   LOGHI_STUDIO_TRAINING=str(home / "training"))
        proc = subprocess.Popen([sys.executable, str(Path(server.__file__)), str(port)], env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            codes = None
            for _ in range(50):
                try:
                    req = urllib.request.Request(f"http://127.0.0.1:{port}/", headers={"Host": "start.example"})
                    with urllib.request.urlopen(req, timeout=5) as r:
                        codes = r.status
                    break
                except urllib.error.HTTPError as e:
                    codes = e.code
                    break
                except OSError:
                    if proc.poll() is not None:
                        break
                    time.sleep(0.2)
            self.assertEqual(codes, 200, proc.stderr.read().decode("utf-8", "replace")[-600:] if proc.poll() is not None else "no answer")
        finally:
            proc.kill()
            proc.wait(timeout=10)
            proc.stderr.close()

    def test_server_mode_login_and_roles(self):
        import auth
        accounts = auth.Auth(Path(TMP.name) / "accounts")
        pw_admin, pw_viewer = auth.make_password(), auth.make_password()
        self.assertRegex(pw_admin, r"^([a-z]+-){4}\d{3}$")
        accounts.set_user("Beheer", "admin", pw_admin)
        accounts.set_user("kijker", "viewer", pw_viewer)
        self.assertRaises(ValueError, accounts.set_user, "x", "admin", "short")
        self.assertNotIn(pw_admin, accounts.file.read_text(encoding="utf-8"))      # only a hash is stored
        srv = server.make_server(0, accounts, ["loghi.example"], "/", secure=False)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def call(path, method="GET", body=None, cookie=None, host="loghi.example", origin=None):
            h = {"Host": host}
            if body is not None:
                h["Content-Type"] = "application/json"
            if cookie:
                h["Cookie"] = cookie
            if origin:
                h["Origin"] = origin
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=h,
                                         data=json.dumps(body).encode() if body is not None else None)
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, r.read().decode("utf-8"), r.headers
            except urllib.error.HTTPError as e:
                return e.code, e.read().decode("utf-8"), e.headers
        try:
            # nobody logged in: the login page and nothing else
            code, body, head = call("/")
            self.assertEqual(code, 200)
            self.assertIn('id="password"', body)
            self.assertNotIn("search-form", body)
            self.assertEqual(head["X-Frame-Options"], "DENY")
            for path in ("/api/collections", "/api/me", "/api/search?c=proef&q=jan", "/img/proef/vol1/000001.jpg"):
                self.assertEqual(call(path)[0], 401, path)
            self.assertEqual(call("/api/names", "POST", {"label": "Jan Jansen"})[0], 401)
            self.assertEqual(call("/", host=f"127.0.0.1:{port}")[0], 403)             # unknown host name
            self.assertEqual(call("/api/login", "POST", {"user": "kijker", "password": pw_viewer}, origin="https://evil.example")[0], 403)
            # wrong password, unknown name: the same answer
            self.assertEqual(call("/api/login", "POST", {"user": "kijker", "password": "wrong"})[0], 401)
            self.assertEqual(call("/api/login", "POST", {"user": "nobody", "password": pw_viewer})[0], 401)
            # viewer: may look and search, not change; sees no folders
            code, body, head = call("/api/login", "POST", {"user": "Kijker", "password": pw_viewer})
            self.assertEqual((code, json.loads(body)["role"]), (200, "viewer"))
            self.assertIn("HttpOnly", head["Set-Cookie"])
            self.assertIn("SameSite=Lax", head["Set-Cookie"])
            viewer = head["Set-Cookie"].split(";")[0]
            self.assertIn("search-form", call("/", cookie=viewer)[1])
            self.assertEqual(json.loads(call("/api/me", cookie=viewer)[1]), {"user": "kijker", "role": "viewer", "real": "viewer",
                                                                              "temp": True, "mode": "server"})
            cols = json.loads(call("/api/collections", cookie=viewer)[1])
            self.assertEqual(cols[0]["id"], "proef")
            self.assertNotIn("root", cols[0])
            self.assertEqual(call("/api/search?c=proef&q=jan", cookie=viewer)[0], 200)
            self.assertEqual(call("/api/search?c=proef&q=(a%2B)%2B%24&mode=regex", cookie=viewer)[0], 400)    # not from a visitor
            # a collection with scans for own use only does not exist in server mode
            server.COLL.get("proef")["private"] = True
            server.COLL.hide_private = True
            try:
                self.assertEqual(json.loads(call("/api/collections", cookie=viewer)[1]), [])
                self.assertEqual(call("/img/proef/0001/000001.jpg", cookie=viewer)[0], 400)
                self.assertEqual(call("/api/search?c=proef&q=jan", cookie=viewer)[0], 400)
            finally:
                server.COLL.hide_private = False
                server.COLL.get("proef")["private"] = False
            # shown on purpose (LOGHI_SHOW_PRIVATE=1): the page still knows, so a printed sheet says "own use only"
            server.COLL.get("proef")["private"] = True
            try:
                self.assertIs(json.loads(call("/api/collections", cookie=viewer)[1])[0]["private"], True)
            finally:
                server.COLL.get("proef")["private"] = False
            self.assertEqual(len(json.loads(call("/api/collections", cookie=viewer)[1])), 1)
            for path in ("/api/browse", "/api/queue", "/api/jobs", "/api/queue/books?c=proef", "/api/health", "/api/update",
                         "/api/update?fresh=1"):
                self.assertEqual(call(path, cookie=viewer)[0], 403, path)
            self.assertEqual(call("/api/lists", "POST", {"title": "x"}, cookie=viewer)[0], 403)
            self.assertEqual(call("/api/collections/proef", "DELETE", cookie=viewer)[0], 403)
            # admin: the lists of names, nothing on the disk
            code, body, head = call("/api/login", "POST", {"user": "beheer", "password": pw_admin})
            admin = head["Set-Cookie"].split(";")[0]
            code, body, _ = call("/api/lists", "POST", {"title": "Servertest"}, cookie=admin)
            self.assertEqual(code, 201)
            # a new version is never put in place through the browser on a server, not by the admin either
            self.assertEqual(call("/api/update", "POST", {}, cookie=admin)[0], 403)
            self.assertEqual(call("/api/update?fresh=1", cookie=admin)[0], 403)
            self.assertEqual(call(f"/api/lists/{json.loads(body)['id']}", "DELETE", cookie=admin)[0], 200)
            for path, method, data in (("/api/queue", "POST", {"collection": "proef", "books": ["vol1"]}),
                                       ("/api/collections", "POST", {"title": "x", "root": TMP.name}),
                                       ("/api/books", "POST", {"collection": "proef"}), ("/api/queue/settings", "PUT", {"cpus": 1}),
                                       ("/api/health/pull", "POST", {}), ("/api/shutdown", "POST", {"force": True})):
                self.assertEqual(call(path, method, data, cookie=admin)[0], 403, path)
            # checking lines: the admin and a corrector may, a viewer may not; a corrector may do nothing else
            accounts.set_user("Lezer", "corrector", pw_admin)
            corr = call("/api/login", "POST", {"user": "lezer", "password": pw_admin})[2]["Set-Cookie"].split(";")[0]
            check = {"collection": "proef", "book": "0001", "scan": "000001", "line": "l1", "text": "Jan Haijes tot Sexbierum"}
            self.assertEqual(call("/api/corrections", "POST", check, cookie=viewer)[0], 403)
            code, body, _ = call("/api/corrections", "POST", check, cookie=corr)
            self.assertEqual((code, json.loads(body)["line"]["by"]), (201, "Lezer"))
            self.assertEqual(call("/api/corrections", "POST", dict(check, state="undone"), cookie=admin)[0], 201)
            self.assertEqual(call("/api/lists", "POST", {"title": "x"}, cookie=corr)[0], 403)
            self.assertEqual(call("/api/corrections/export", "POST", {"collection": "proef"}, cookie=admin)[0], 403)
            self.assertEqual(call("/api/corrections/export?c=proef", cookie=admin)[0], 403)
            self.assertEqual(call("/api/corrections?c=proef", cookie=viewer)[0], 200)
            # logging out ends the session
            self.assertEqual(call("/api/logout", "POST", {}, cookie=viewer)[0], 200)
            self.assertEqual(call("/api/me", cookie=viewer)[0], 401)
            self.assertEqual(call("/api/me", cookie=admin)[0], 200)
            # five wrong passwords: a pause, also for the right password
            for _ in range(5):
                call("/api/login", "POST", {"user": "kijker", "password": "wrong"})
            self.assertEqual(call("/api/login", "POST", {"user": "kijker", "password": pw_viewer})[0], 429)
        finally:
            srv.shutdown()
            srv.server_close()
        # the local application still needs no login
        self.assertEqual(self.call("/api/me")[1], {"user": None, "role": "admin", "real": "admin", "temp": False, "mode": "local"})

    # ---- lines checked by a person, and the training set made from them
    def correct(self, line, text=None, state="checked", scan="000001"):
        return self.call("/api/corrections", "POST", {"collection": "proef", "book": "0001", "scan": scan,
                                                      "line": line, "text": text, "state": state})

    def test_corrections(self):
        import corrections
        book = self.root / "0001"
        before = {p: p.read_bytes() for p in (book / "page" / "000001.xml", book / "txt" / "000001.txt")}
        _, page = self.call("/api/page?c=proef&v=0001&s=000001")
        self.assertEqual([l["id"] for l in page["lines"]], ["l1", "l2", "l3"])
        self.assertNotIn("checked", page["lines"][1])
        try:
            # a line that was read wrong, a line that was read right, a line nobody can read
            code, r = self.correct("l2", "  ende Aeffke  Claeses dochter ")
            self.assertEqual(code, 201)
            self.assertEqual((r["line"]["text"], r["line"]["orig"], r["line"]["checked"], r["line"]["by"]),
                             ("ende Aeffke Claeses dochter", "ende Aeffke Claeses", "corrected", "local"))
            self.assertEqual(self.correct("l1", "Jan Haijes tot Sexbierum")[1]["line"]["checked"], "confirmed")
            self.assertEqual(self.correct("l3", state="unreadable")[1]["line"]["checked"], "unreadable")
            for p, data in before.items():                      # Loghi's own files are never touched
                self.assertEqual(p.read_bytes(), data)
            store = Path(TMP.name) / "settings" / "corrections" / "proef" / "0001.jsonl"
            self.assertEqual(len(store.read_text(encoding="utf-8").splitlines()), 3)
            # refused: an empty line, a line that is not there, an unknown state, a wrong book name
            self.assertEqual(self.correct("l1", "   ")[0], 400)
            self.assertEqual(self.correct("l9", "x")[0], 400)
            self.assertEqual(self.correct("l1", "x", state="guess")[0], 400)
            self.assertEqual(self.call("/api/corrections", "POST", {"collection": "proef", "book": "..", "scan": "000001",
                                                                    "line": "l1", "text": "x"})[0], 400)
            self.assertEqual(len(store.read_text(encoding="utf-8").splitlines()), 3)
            # View and Search give the checked text; the unreadable line keeps what Loghi read
            _, page = self.call("/api/page?c=proef&v=0001&s=000001")
            self.assertEqual([l["text"] for l in page["lines"]],
                             ["Jan Haijes tot Sexbierum", "ende Aeffke Claeses dochter", "BBrongersmallsce"])
            self.assertEqual([l.get("checked") for l in page["lines"]], ["confirmed", "corrected", "unreadable"])
            self.assertEqual([l["text"] for l in server.read_page("proef", "0001", "000001", raw=True)["lines"]][1], "ende Aeffke Claeses")
            _, r = self.call("/api/search?c=proef&q=dochter&mode=loose")
            self.assertEqual((r["total"], r["results"][0]["n"]), (1, 2))
            # numbers: 7 letters added on 27 letters of right text in the line that was wrong
            _, s = self.call("/api/corrections?c=proef")
            b = s["books"]["0001"]
            self.assertEqual((b["checked"], b["corrected"], b["unreadable"], b["scans"]), (2, 1, 1, 1))
            self.assertEqual((b["errors"], b["chars"]), (8, 24 + 27))
            self.assertEqual(s["total"]["checked"], 2)
            self.assertFalse(s["private"])
            # what to check next: nothing is left; after withdrawing a check that line comes back
            self.assertIsNone(self.call("/api/corrections/next?c=proef&v=0001")[1]["next"])
            self.assertEqual(self.correct("l3", state="undone")[0], 201)
            self.assertEqual(self.correct("l3", state="undone")[0], 400)
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001")[1]["next"], {"scan": "000001", "n": 3})
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&order=unsure")[1]["next"], {"scan": "000001", "n": 3})
            self.assertIsNone(self.call("/api/corrections/next?c=proef&v=0001&s=000001&n=3")[1]["next"])
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&order=x")[0], 400)
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&order=unsure&s=..%2F..%2Fx&n=1")[0], 400)

            # the scan is read again (new line ids, lines moved a little): the checks stay with their lines
            again = PAGE.replace('id="l1"', 'id="n1"').replace('id="l2"', 'id="n2"').replace('id="l3"', 'id="n3"') \
                        .replace("10,50 500,50 500,80 10,80", "12,51 498,51 498,82 12,82").replace("ende Aeffke Claeses", "ende Aeffke Cloeses")
            (book / "page" / "000001.xml").write_text(again, encoding="utf-8")
            _, page = self.call("/api/page?c=proef&v=0001&s=000001")
            self.assertEqual([(l["id"], l.get("checked")) for l in page["lines"]], [("n1", "confirmed"), ("n2", "corrected"), ("n3", None)])
            self.assertEqual((page["lines"][1]["text"], page["lines"][1]["orig"]), ("ende Aeffke Claeses dochter", "ende Aeffke Cloeses"))
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001")[1]["next"], {"scan": "000001", "n": 3})
            fix = server.CORR.index_fix("proef", "0001")
            self.assertEqual(fix("000001", ["Jan Haijes tot Sexbierum", "ende Aeffke Cloeses", "x"])[1], "ende Aeffke Claeses dochter")
            (book / "page" / "000001.xml").write_bytes(before[book / "page" / "000001.xml"])

            # the training set: only checked lines, in Loghi's format; a scan read enlarged goes in enlarged
            self.assertEqual(self.call("/api/corrections/export?c=proef")[1]["last"], None)
            (book / readqueue.MARKER).write_text(json.dumps({"enlarged": {"000001": 2}}), encoding="utf-8")
            real, readqueue.enlarge_scan = readqueue.enlarge_scan, lambda src, dst, factor: Path(dst).write_bytes(b"x" * factor)
            try:
                man = server.CORR.export("proef")
            finally:
                readqueue.enlarge_scan = real
                (book / readqueue.MARKER).unlink()
            out = Path(TMP.name) / "training" / "proef"
            # line l2 has no baseline in the PageXML, so Loghi cannot cut it out: it is counted and left out
            self.assertEqual((man["lines"], man["scans"], man["cut"], man["books"]), (1, 1, True, {"0001": 1}))
            self.assertEqual((out / "gt" / "0001_000001.jpg").read_bytes(), b"xx")
            gt = (out / "gt" / "page" / "0001_000001.xml").read_text(encoding="utf-8")
            self.assertIn('imageWidth="2000" imageHeight="1600"', gt)
            self.assertIn('<TextLine id="l1"><Coords points="20,20 1000,20 1000,80 20,80"/><Baseline points="20,70 1000,70"/>', gt)
            self.assertNotIn('id="l2"', gt)
            self.assertNotIn('id="l3"', gt)
            cut = [c for c in self.engine.calls if c[0] == "traincut"]
            self.assertEqual(len(cut), 1)
            rows = (out / "training_all.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(rows, ["/work/lines/0001_000001/0001_000001-l1.png\tJan Haijes tot Sexbierum"])
            self.assertEqual(man["no_baseline"], 1)
            both = (out / "training_all_train.txt").read_text(encoding="utf-8") + (out / "training_all_val.txt").read_text(encoding="utf-8")
            self.assertEqual(both.splitlines(), rows)
            self.assertFalse((out / corrections.OWN_USE).exists())
            self.assertIn("create-train-data.sh", (out / "README.txt").read_text(encoding="utf-8"))
            # scans for own use only: the set says so; without Docker the ground truth is still made
            self.assertEqual(self.call("/api/collections/proef", "PUT", {"private": True})[1]["private"], True)
            self.engine.down = True
            try:
                man = server.CORR.export("proef")
            finally:
                self.engine.down = False
                self.call("/api/collections/proef", "PUT", {"private": False})
            self.assertEqual((man["cut"], man["private"], man["checked"]), (False, True, 1))
            self.assertTrue((out / corrections.OWN_USE).exists())
            self.assertFalse((out / "lines").exists())
            code, job = self.call("/api/corrections/export", "POST", {"collection": "proef"})
            self.assertEqual(code, 202)
            for _ in range(100):
                job = self.call("/api/corrections/export?c=proef")[1]
                if not job["running"]:
                    break
                threading.Event().wait(0.05)
            self.assertEqual((job["state"], job["last"]["lines"], job["last"]["private"]), ("done", 1, False))
            self.assertFalse((out / corrections.OWN_USE).exists())
        finally:
            (book / "page" / "000001.xml").write_bytes(before[book / "page" / "000001.xml"])
            for lid in ("l1", "l2", "l3"):
                self.correct(lid, state="undone")
        _, page = self.call("/api/page?c=proef&v=0001&s=000001")
        self.assertEqual([l.get("checked") for l in page["lines"]], [None, None, None])
        self.assertEqual(self.call("/api/search?c=proef&q=dochter&mode=loose")[1]["total"], 0)
        self.assertEqual(self.call("/api/corrections?c=proef")[1]["books"], {})

    def test_corrections_partial(self):
        # only some words corrected: shown in View and Search, counted apart, never a training line
        try:
            code, r = self.correct("l2", "ende Aeffke Clases", state="partial")
            self.assertEqual(code, 201)
            self.assertEqual((r["line"]["text"], r["line"]["orig"], r["line"]["checked"]),
                             ("ende Aeffke Clases", "ende Aeffke Claeses", "partial"))
            self.assertEqual(self.correct("l1", "  ", state="partial")[0], 400)
            self.assertEqual(self.correct("l1", "Jan  Haijes tot Sexbierum", state="partial")[0], 400)   # nothing changed: a slip of the hand
            _, page = self.call("/api/page?c=proef&v=0001&s=000001")
            self.assertEqual([l.get("checked") for l in page["lines"]], [None, "partial", None])
            _, r = self.call("/api/search?c=proef&q=Clases&mode=exact")
            self.assertEqual((r["total"], r["results"][0]["n"]), (1, 2))
            fix = server.CORR.index_fix("proef", "0001")
            self.assertEqual(fix("000001", ["Jan Haijes tot Sexbierum", "ende Aeffke Claeses", "x"])[1], "ende Aeffke Clases")
            b = self.call("/api/corrections?c=proef")[1]["books"]["0001"]
            self.assertEqual((b["checked"], b["corrected"], b["partial"], b["chars"]), (0, 0, 1, 0))
            # the line counts as done when looking for the next line to check
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&s=000001&n=1")[1]["next"], {"scan": "000001", "n": 3})
            man = server.CORR.export("proef", cut=False)
            self.assertEqual((man["checked"], man["lines"]), (0, 0))
        finally:
            self.correct("l2", state="undone")
        self.assertEqual(self.call("/api/corrections?c=proef")[1]["books"], {})

    def test_corrections_save_stays_fast_and_survives_a_torn_line(self):
        import corrections
        store = Path(TMP.name) / "settings" / "corrections" / "proef" / "0001.jsonl"
        store.parent.mkdir(parents=True, exist_ok=True)
        kept = store.read_bytes() if store.exists() else None
        orig = "ende Aeffke Claeses dochter van Sexbierum"
        real_read, real_distance = Path.read_text, corrections.distance
        try:
            # a book with 3000 checked lines on other scans
            with open(store, "w", encoding="utf-8", newline="\n") as f:
                for i in range(3000):
                    f.write(json.dumps({"scan": f"{i // 30 + 10:06d}", "line": f"x{i}", "n": i % 30 + 1, "state": "checked",
                                        "user": "local", "time": 1, "orig": orig, "coords": "1,1 9,1 9,9 1,9",
                                        "text": f"{orig} {i}"}) + "\n")
            self.assertEqual(server.CORR.counts("proef", "0001")["checked"], 3000)
            # a save neither reads the whole file again nor works out the letters of every line again
            read, worked = [], []
            Path.read_text = lambda p, *a, **k: read.append(Path(p).name) or real_read(p, *a, **k)
            corrections.distance = lambda a, b: worked.append(b) or real_distance(a, b)
            try:
                r = server.CORR.save("proef", "0001", "000001", "l2", "ende Aeffke Claeses tot Stiens", "checked", "local")
                self.assertEqual(r["book"]["checked"], 3001)
                r = server.CORR.save("proef", "0001", "000001", "l1", "", "unreadable", "local")
                r = server.CORR.save("proef", "0001", "000001", "l1", "", "undone", "local")
            finally:
                Path.read_text, corrections.distance = real_read, real_distance
            self.assertNotIn("0001.jsonl", read)
            self.assertEqual(worked, ["ende Aeffke Claeses tot Stiens"])
            self.assertEqual(r["book"]["checked"], 3001)
            # what the cache holds is what reading the file gives
            mem = server.CORR._load("proef", "0001")
            server.CORR._cache.clear()
            self.assertEqual(server.CORR._load("proef", "0001"), mem)
            # a torn last line (the computer stopped while writing): the next save still counts
            with open(store, "a", encoding="utf-8", newline="\n") as f:
                f.write('{"scan": "000001", "line": "l1", "n": 1, "sta')
            self.assertEqual(server.CORR.save("proef", "0001", "000001", "l3", "BBrongersma", "checked", "local")["book"]["checked"], 3002)
            server.CORR._cache.clear()
            server.CORR._sums.clear()
            self.assertEqual(server.CORR.counts("proef", "0001")["checked"], 3002)
            self.assertIn("l3", server.CORR._load("proef", "0001")["000001"])

            # a file that does not take the whole line: an error, not "saved"; the next save works again
            class Short:
                def __init__(self, f):
                    self.f = f

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    self.f.close()

                def write(self, b):
                    return self.f.write(b[:len(b) // 2])

                def flush(self):
                    self.f.flush()

                def fileno(self):
                    return self.f.fileno()
            corrections.open = lambda p, mode="r", *a, **k: Short(open(p, mode, *a, **k)) if mode == "ab" else open(p, mode, *a, **k)
            try:
                code, r = self.correct("l1", "Jan Haijes tot Sexbierum")
            finally:
                del corrections.open
            self.assertEqual((code, r["error"]), (400, corrections.SAVE_FAILED))
            self.assertEqual(self.correct("l1", "Jan Haijes tot Sexbierum")[0], 201)
            server.CORR._cache.clear()
            server.CORR._sums.clear()
            self.assertEqual(server.CORR.counts("proef", "0001")["checked"], 3003)
        finally:
            Path.read_text, corrections.distance = real_read, real_distance
            if kept is None:
                store.unlink(missing_ok=True)
            else:
                store.write_bytes(kept)
            server.CORR._cache.clear()
            server.CORR._sums.clear()
        self.assertEqual(self.call("/api/corrections?c=proef")[1]["books"], {})

    def test_corrections_index_of_names(self):
        # an index made by people: the names of the deed on a scan, and the lines with a name that was nearly read right
        index = Path(TMP.name) / "index.json"
        index.write_text(json.dumps({"deeds": {
            "a": {"date": ["1638", "12", "7"], "folio": "326", "scans": [["0001", "000001"]],
                  "people": [{"name": "Jan Haijes", "role": "other:Koper", "place": "Sexbierum"}, {"name": "Aeffke Claesen", "role": None, "place": None}]},
            "b": {"date": [], "scans": [["0001", "000001"]], "people": [{"name": "Nedergerecht proef", "role": "other:Vermeld"}]}}}), encoding="utf-8")
        self.assertFalse(self.call("/api/corrections?c=proef")[1]["index"])
        self.assertEqual(self.call("/api/corrections/index?c=proef&v=0001&s=000001")[1], {"here": [], "before": []})
        self.assertEqual(self.call("/api/collections/proef", "PUT", {"index": str(index) + ".missing"})[0], 400)
        self.assertEqual(self.call("/api/collections/proef", "PUT", {"index": str(index)})[0], 200)
        try:
            self.assertTrue(self.call("/api/corrections?c=proef")[1]["index"])
            _, r = self.call("/api/corrections/index?c=proef&v=0001&s=000001")
            self.assertEqual(r["before"], [])
            self.assertEqual(r["here"], [{"date": "7-12-1638", "folio": "326", "people": [
                {"name": "Jan Haijes", "role": "Koper", "place": "Sexbierum"}, {"name": "Aeffke Claesen", "role": None, "place": None}]}])
            self.assertEqual(len(self.call("/api/corrections/index?c=proef&v=0001&s=000002")[1]["before"]), 1)
            # the index as a search layer: found on the names people read, in any old spelling
            _, r = self.call("/api/search?c=proef&q=jan%20hayes&mode=names")
            self.assertEqual(r["index"]["total"], 1)
            d = r["index"]["results"][0]
            self.assertEqual((d["vol"], d["scan"], d["date"], d["one"], [p["hit"] for p in d["people"]]),
                             ("0001", "000001", "7-12-1638", True, [True, False]))
            _, r = self.call("/api/search?c=proef&q=Klaassen%20Hayes&mode=loose")       # two people of one deed
            self.assertEqual((r["index"]["total"], r["index"]["results"][0]["one"]), (1, False))
            self.assertEqual(self.call("/api/search?c=proef&q=jan%20pieters&mode=fuzzy")[1]["index"]["total"], 0)
            self.assertEqual(self.call("/api/search?c=proef&q=jan%20hayes&mode=names&v=0002")[1]["index"]["total"], 0)
            # "Haijes" and "Aeffke" are read right; "Claeses" is nearly "Claesen": line 2 is the one to look at
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&order=names")[1]["next"], {"scan": "000001", "n": 2})
            self.assertIsNone(self.call("/api/corrections/next?c=proef&v=0001&order=names&s=000001&n=2")[1]["next"])
        finally:
            self.call("/api/collections/proef", "PUT", {"index": ""})
        self.assertIsNone(self.call("/api/corrections/next?c=proef&v=0001&order=names")[1]["next"])

    def test_corrections_proposal(self):
        # a proposal made from several readings: shown per line, with the words the readers did not agree on
        import shutil
        corr = server.CORR
        folder = corr.proposal_dir / "proef" / "0001"
        self.assertEqual(self.call("/api/corrections?c=proef")[1]["proposal"], {})
        self.assertEqual(self.call("/api/corrections/proposal?c=proef&v=0001&s=000001")[1], {"lines": {}})
        self.assertIsNone(self.call("/api/corrections/next?c=proef&v=0001&order=proposal")[1]["next"])
        lines = [l for l in self.call("/api/page?c=proef&v=0001&s=000001")[1]["lines"] if l.get("id")]
        second = lines[1]
        folder.mkdir(parents=True)
        try:
            (folder / "000001.json").write_text(json.dumps({"lines": {
                second["id"]: {"text": "Aeffke Claesen dochter", "words": ["Aeffke", "Claesen", "dochter"],
                               "doubt": [{"at": 1, "word": "Claesen", "readers": {"Loghi": "Claeses", "Opus": "Claesen?"}},
                                         {"at": 9, "word": "weg", "readers": {}}]},
                "no-such-line": {"text": "niets"}}}), encoding="utf-8")
            self.assertEqual(self.call("/api/corrections?c=proef")[1]["proposal"], {"0001": 1})
            got = self.call("/api/corrections/proposal?c=proef&v=0001&s=000001")[1]["lines"]
            self.assertEqual(list(got), [str(second["n"])])
            self.assertEqual(got[str(second["n"])]["text"], "Aeffke Claesen dochter")
            self.assertEqual(got[str(second["n"])]["doubt"], [{"at": 1, "word": "Claesen", "readers": {"Loghi": "Claeses", "Opus": "Claesen?"}}])
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&order=proposal")[1]["next"], {"scan": "000001", "n": second["n"]})
            self.assertIsNone(self.call(f"/api/corrections/next?c=proef&v=0001&order=proposal&s=000001&n={second['n']}")[1]["next"])
            self.assertEqual(self.call("/api/corrections/proposal?c=proef&v=0001&s=..%2Fx")[0], 400)
            (folder / "000001.json").write_text("{damaged", encoding="utf-8")        # a damaged file: no proposal
            corr._prop.clear()
            self.assertEqual(self.call("/api/corrections/proposal?c=proef&v=0001&s=000001")[1], {"lines": {}})
        finally:
            shutil.rmtree(corr.proposal_dir / "proef", ignore_errors=True)
            corr._prop.clear()

    def test_corrections_two_readers(self):
        # a second reading of the same lines: the lines the two read differently, the smallest difference first
        corr = server.CORR
        second = corr.second_dir / "proef" / "0001" / "page"
        corr._second_books.clear()
        self.assertEqual(self.call("/api/corrections?c=proef")[1]["second"], {})
        self.assertEqual(self.call("/api/corrections/other?c=proef&v=0001&s=000001")[1], {"kind": None, "lines": {}})
        self.assertIsNone(self.call("/api/corrections/next?c=proef&v=0001&order=differ")[1]["next"])
        second.mkdir(parents=True)
        (second / "000001.xml").write_text(PAGE.replace("Aeffke Claeses", "Aeffke Claesen").replace("BBrongersmallsce", "Brongersma state")
                                           .replace('id="l3"', 'id="other3"'), encoding="utf-8")
        corr._second_books.clear()
        try:
            self.assertEqual(self.call("/api/corrections?c=proef")[1]["second"], {"0001": "other"})
            _, r = self.call("/api/corrections/other?c=proef&v=0001&s=000001")       # l3 is found by its place, not its id
            self.assertEqual(r, {"kind": "other", "lines": {"1": "Jan Haijes tot Sexbierum", "2": "ende Aeffke Claesen", "3": "Brongersma state"}})
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&order=differ")[1]["next"], {"scan": "000001", "n": 2})
            self.assertEqual(self.call("/api/corrections/next?c=proef&v=0001&order=differ&s=000001&n=2")[1]["next"], {"scan": "000001", "n": 3})
            self.assertIsNone(self.call("/api/corrections/next?c=proef&v=0001&order=differ&s=000001&n=3")[1]["next"])
            self.assertNotEqual(self.call("/api/corrections/other?c=proef&v=0001&s=a%2Fb")[0], 200)
        finally:
            import shutil
            shutil.rmtree(corr.second_dir / "proef", ignore_errors=True)
            corr._second_books.clear()
            corr._diff.clear()
        # the text a book had before it was read again counts as a second reading too
        bak = self.root / "0001" / "page" / "000001.xml.bak"
        bak.write_text(PAGE.replace("Aeffke Claeses", "Aeffke Claesz"), encoding="utf-8")
        try:
            self.assertEqual(self.call("/api/corrections?c=proef")[1]["second"], {"0001": "before"})
            _, r = self.call("/api/corrections/other?c=proef&v=0001&s=000001")
            self.assertEqual((r["kind"], r["lines"]["2"]), ("before", "ende Aeffke Claesz"))
        finally:
            bak.unlink()
            corr._second_books.clear()

    def test_corrections_copy_in_git(self):
        import corrections
        import shutil
        import subprocess
        import types
        if not shutil.which("git"):
            self.skipTest("git is not installed")
        repo = Path(TMP.name) / "repo"
        (repo / "settings" / "corrections" / "proef").mkdir(parents=True)
        (repo / "settings" / "names.json").write_text("{}")
        (repo / "other.txt").write_text("work in progress")

        def git(*args):
            return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True).stdout
        git("init", "-q")
        git("config", "user.name", "test")
        git("config", "user.email", "test@example.invalid")
        git("config", "commit.gpgsign", "false")
        (repo / ".gitignore").write_text("settings/*\n!settings/corrections/\n")
        git("add", ".gitignore", "other.txt")              # staged by somebody else: must stay out of the copy
        c = corrections.Corrections(types.SimpleNamespace(HERE=repo), repo / "settings", repo / "training")
        (c.dir / "proef" / "0001.jsonl").write_text('{"scan": "000001"}\n', encoding="utf-8")
        state = c.backup()
        self.assertEqual(git("log", "--name-only", "--format=%s").split(), ["Corrections:", "copy", "of", "the", "checked", "lines",
                                                                             "settings/corrections/proef/0001.jsonl"])
        self.assertIn("other.txt", git("status", "--porcelain"))          # still only staged
        self.assertNotIn("names.json", git("status", "--porcelain", "--untracked-files=all"))
        self.assertFalse(state["ok"])                                       # no place to push to: said, not hidden
        self.assertIn("sending it on failed", state["message"])
        self.assertEqual(len(git("log", "--format=%h").split()), 1)
        c.backup()                                                          # nothing new: no second commit
        self.assertEqual(len(git("log", "--format=%h").split()), 1)
        # outside a git repository nothing happens
        self.assertIsNone(server.CORR.backup())
        self.assertIsNone(self.call("/api/corrections?c=proef")[1]["backup"])

    def test_corrections_pure(self):
        import corrections
        self.assertEqual(corrections.distance("Cloeses", "Claeses"), 1)
        self.assertEqual(corrections.distance("", "abc"), 3)
        self.assertEqual(corrections.overlap((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)
        self.assertEqual(corrections.overlap((0, 0, 10, 10), (20, 20, 30, 30)), 0.0)
        self.assertEqual(corrections.scale_points("1,2 3,4", 2), "2,4 6,8")
        self.assertEqual(corrections.clean_text("Jän  Jans"), "Jän Jans")
        self.assertRaises(ValueError, corrections.clean_text, "x" * 501)
        self.assertRaises(ValueError, corrections.clean_text, None)

    def test_browse(self):
        code, r = self.call("/api/browse?path=" + urllib.request.quote(str(self.root)))
        self.assertEqual(code, 200)
        self.assertEqual([f["name"] for f in r["folders"]], ["0001", "0002"])
        code, r = self.call("/api/browse?path=" + urllib.request.quote(str(self.root / "0001")))
        self.assertEqual(r["images"], 2)
        self.assertEqual(self.call("/api/browse?path=Q%3A%5Cbestaat%5Cniet")[0], 400)


if __name__ == "__main__":
    unittest.main()
