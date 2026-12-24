"""Checks on the documentation: links that lead nowhere, and numbers that were left behind.

Run:  python -m unittest tests.test_docs        (standard library only, nothing is fetched)
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/stiensnet-beep/loghi-studio"
PAGES = sorted([ROOT / n for n in ("README.md", "CHANGELOG.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md",
                                   "deploy/SERVER-MODE.md")]
               + list((ROOT / "docs").glob("*.md")) + list((ROOT / ".github").rglob("*.md")))
FORMS = sorted((ROOT / ".github" / "ISSUE_TEMPLATE").glob("*.yml"))
# places in the README that releases, answers in issues and the program itself (tab Queue) link to
OLD_ANCHORS = ("installing-loghi-for-reading-books", "starting-and-stopping", "starting", "upgrading-and-backup",
               "1-what-is-needed", "3-the-models", "books-that-loghi-has-read-before")


def read(path):
    return path.read_text(encoding="utf-8")


def without_code(text):
    """The text without blocks and pieces of code: a # or a [ ] in there is no heading and no link."""
    return re.sub(r"`[^`\n]*`", "``", re.sub(r"^ *```.*?^ *```", "", text, flags=re.S | re.M))


def anchors(path):
    """The places in a page that a link can point to, as GitHub makes them from the headings."""
    text = re.sub(r"^ *```.*?^ *```", "", read(path), flags=re.S | re.M)
    out = set(re.findall(r'<a id="([^"]+)"', text))
    for title in re.findall(r"^#{1,6} +(.+?) *$", text, flags=re.M):
        title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
        slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        n, name = 0, slug
        while name in out:
            n += 1
            name = f"{slug}-{n}"
        out.add(name)
    return out


class DocsTest(unittest.TestCase):
    def check(self, source, link):
        """One link: a file of this repository (relative, or by its address on GitHub) and the place in it."""
        where = f"{source.relative_to(ROOT).as_posix()}: {link}"
        if link.startswith(REPO + "/issues/new?template="):
            self.assertTrue((ROOT / ".github" / "ISSUE_TEMPLATE" / link.split("=", 1)[1]).is_file(), where)
            return
        if link.startswith(REPO + "/blob/main/"):
            base, link = ROOT, link[len(REPO + "/blob/main/"):]
        elif link.startswith(REPO + "#"):
            base, link = ROOT, "README.md" + link[len(REPO):]
        elif re.match(r"[a-z]+:", link):
            return
        else:
            base = source.parent
        name, _, place = link.partition("#")
        target = (base / name).resolve() if name else source
        self.assertTrue(target.is_file(), where)
        if place:
            self.assertIn(place, anchors(target), where)

    def test_links(self):
        for page in PAGES:
            text = without_code(read(page))
            links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r"^\[[^\]]+\]: +(\S+)", text, flags=re.M)
            for link in links:
                with self.subTest(page=page.name, link=link):
                    self.check(page, link)

    def test_links_in_forms_and_program(self):
        for source in FORMS + [ROOT / "index.html"]:
            for link in set(re.findall(re.escape(REPO) + r"[^\s\"')>\\]*", read(source))):
                with self.subTest(source=source.name, link=link):
                    self.check(source, link)

    def test_old_places_in_the_readme(self):
        self.assertEqual(set(OLD_ANCHORS) - anchors(ROOT / "README.md"), set())

    def test_every_page_is_in_the_index(self):
        index = read(ROOT / "docs" / "README.md")
        # laptop-prompt.md is a note of the maker that is not in the public repository
        for page in (ROOT / "docs").glob("*.md"):
            if page.name not in ("README.md", "laptop-prompt.md"):
                self.assertIn(f"({page.name})", index)

    def test_pictures_have_a_description(self):
        for page in PAGES:
            for alt, link in re.findall(r"!\[([^\]]*)\]\(([^)\s]+)\)", read(page)):
                self.assertTrue(alt.strip(), f"{page.name}: {link}")

    def test_version_in_the_citation(self):
        version = re.search(r'^VERSION = "([^"]+)"', read(ROOT / "server.py"), re.M).group(1)
        self.assertEqual(re.search(r"^version: (\S+)", read(ROOT / "CITATION.cff"), re.M).group(1), version)


if __name__ == "__main__":
    unittest.main()
