# How the program is built

Loghi-studio is a small web server in Python and one web page. It uses the standard library of Python only (Pillow is
optional), and there is no build step. Loghi runs beside it, in Docker.

```mermaid
flowchart LR
    B["Browser<br>index.html"] <--> S["server.py<br>web server and API"]
    S --> N["names.py<br>name finder"]
    S --> A["books.py<br>adding books"]
    S --> C["corrections.py<br>checked lines"]
    S --> Q["readqueue.py<br>reading queue"]
    Q --> D["Loghi in Docker"]
    D --> F[("Book folder<br>scans, page, txt")]
    S --> F
```

In words: the browser talks to `server.py`, which hands the work to the other modules. The reading queue starts Loghi in
Docker, and the text that Loghi makes is put in the folder of the book. The server reads the scans and the text from there.

## The program
| File | What it is |
|---|---|
| `server.py` | web server and API. On the own computer it listens on 127.0.0.1 only and refuses requests from other websites |
| `index.html` | the whole page |
| `names.py` | the name finder |
| `books.py` | adding books, and taking over text of an earlier reading |
| `readqueue.py` | the reading queue |
| `corrections.py` | lines checked by a person, and the training set |
| `health.py` | the tab Check |
| `update.py` | looking for a new version and putting it in place |
| `launch.py` | starting and stopping, used by the start and stop scripts |
| `auth.py`, `login.html` | accounts and the login page in server mode |
| `lang/translations.json` | the Dutch and Frisian texts; English is the source |
| `reading_errors.json` | which letter changes are typical reading errors of Loghi |

## Tools
| File | What it does |
|---|---|
| `tools_i18n_build.py` | puts the translations into `index.html` and checks them |
| `tools_gedcom_names.py` | makes an import file for the name finder from a GEDCOM file |
| `tools_reading_errors.py` | learns `reading_errors.json` from an index made by people; `--measure` shows what it brings |
| `tools_index_recall.py` | counts how many names of an index the text holds |
| other `tools_*`, `runpod_jobs/` | research scripts behind [FINDINGS.md](FINDINGS.md) |

## Folders made while it runs
None of these are in git.

- `settings/`: collections, names, jobs and the queue (made at the first start), and `corrections/`: the lines checked by
  people. See [Upgrading and backup](upgrading-and-backup.md).
- `cache/`: the search index, name hits, the certainty of the lines (`conf/`), Loghi logs, `server.err` of the start script, and
  `update/` with the files of the earlier version after an update.
- `training/`: training sets made from the corrections.

## Rules the code keeps to
- Scans, PageXML and text of a book are never changed. Adding and reading a book only add files.
- Scans, models and the text read by Loghi do not go into git. Lines checked by people only when you switch that on yourself.
- Every text of the interface exists in English, Dutch and Frisian.
- Meaning is never carried by colour alone, and everything works with the keyboard.

## Environment variables
For server mode see [SERVER-MODE.md](../deploy/SERVER-MODE.md). For a trial that leaves your own data alone:

- `LOGHI_STUDIO_SETTINGS`, `LOGHI_STUDIO_CACHE` and `LOGHI_STUDIO_TRAINING`: other folders for the settings, the cache and the
  training sets.

## Tests
```
python -m unittest discover -s tests
```

Docker is replaced by a fake, and no scans of yours are touched. On GitHub the tests run on Windows, Linux and macOS, with
Python 3.10 and 3.14, with and without Pillow. How to help: [CONTRIBUTING.md](../CONTRIBUTING.md).
