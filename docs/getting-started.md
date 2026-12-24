# Getting started

This page brings you from the download to the first book on your screen. Loghi itself is not needed for that: looking,
searching, the name finder and correcting work without it.

## What you need
- **Python 3.10 or newer**, from [python.org](https://www.python.org/downloads/). On Windows, tick "Add python.exe to
  PATH" while installing. Loghi-studio uses the standard library of Python only.
- **A web browser.**
- **Recommended: Pillow**, a small addition to Python. With it, Loghi-studio can enlarge small scans before Loghi reads
  them; on small writing that found about half more text ([what we measured](FINDINGS.md), section 1). Install it with the
  button in the tab Check, or with `python -m pip install pillow`.
- **Only for reading books: Docker and Loghi.** See [Installing Loghi for reading books](installing-loghi.md).

## Download
1. Open the [latest release](https://github.com/stiensnet-beep/loghi-studio/releases/latest) and download the file
   `loghi-studio-<version>.zip`.
2. Unpack it into a folder of your own, for example in your Documents folder. Your settings are kept in that folder too, so
   choose a place where you may write.

## Start and stop
| | Windows | macOS and Linux |
|---|---|---|
| Start | double-click `start_loghi_studio.bat` | `./start_loghi_studio.sh` |
| Stop | double-click `stop_loghi_studio.bat` | `./stop_loghi_studio.sh` |
| Another port | `start_loghi_studio.bat 8772` | `./start_loghi_studio.sh 8772` |

- The start script waits until Loghi-studio answers and then opens http://127.0.0.1:8771/ in the browser. The window can
  be closed; Loghi-studio keeps running.
- When it does not start, the window says why, for example that Python is missing or that the port is taken by another
  program. See also [Troubleshooting](troubleshooting.md).
- Stopping while Loghi is reading a book asks first. It breaks off the scans being read (at most one chunk); those are read
  again at the next start.
- When you started on another port, stop with the same number: `stop_loghi_studio.bat 8772`.
- Without the scripts: `python launch.py start`, `python launch.py stop` and `python launch.py status`, or just
  `python server.py 8771` (stop that one with Ctrl+C).

Loghi-studio listens on your own computer only. Nobody else can open the page, unless you set up
[server mode](../deploy/SERVER-MODE.md).

## Your first collection
A **collection** is a folder with one sub-folder for every book. A **book** is a folder with scans:

```
my-archive/                 the collection
    0090/                   a book
        000001.jpg          the scans
        000002.jpg
        page/000001.xml     the lines and their text, made by Loghi (PageXML)
        txt/000001.txt      the text alone
    0091/
```

1. Open the tab Collections, give the collection a name and choose its folder (`my-archive` in the example).
2. Open the tab View and choose a book.

- The folders `page` and `txt` do not have to be there. They appear when Loghi reads the book.
- Did Loghi read your books before? Then see
  [Books that Loghi has read before](reading-books.md#books-that-loghi-has-read-before).
- The names of the scans may hold letters, digits, dots, hyphens and underscores.
- No scans of your own yet? The tab Add can download a book from Tresoar, the Frisian archive.

## Next
- Let Loghi read your books: [Installing Loghi](installing-loghi.md), then [Reading books](reading-books.md).
- See what every tab does: [The tabs](using-loghi-studio.md).
