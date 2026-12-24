# Loghi-studio

[![Tests on Windows and Linux](https://github.com/stiensnet-beep/loghi-studio/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/stiensnet-beep/loghi-studio/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/stiensnet-beep/loghi-studio?label=release)](https://github.com/stiensnet-beep/loghi-studio/releases/latest)
[![Python 3.10 or newer](https://img.shields.io/badge/python-3.10%2B-blue)](docs/getting-started.md)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

Read, search and correct handwritten archive books on your own computer. Loghi-studio is a local web application around
[Loghi](https://github.com/knaw-huc/loghi), the handwritten text recognition software of the KNAW Humanities Cluster. It
was made for 17th-century Frisian court, orphan and recess books, and it is built to be fully usable with a keyboard and a
screen reader. The interface is in English, Dutch and Frisian.

![The tab View of Loghi-studio: a handwritten page on the left, and the text that was read on the right](docs/screenshots/view.png)

**See it first:** [a tour in five minutes](https://youtu.be/SSV0_vSq7M4) on YouTube, spoken in English, with English and Dutch
subtitles. More pictures: [Correct](docs/screenshots/correct.png) and [Search](docs/screenshots/search.png).

## What it does
- **View**: the scan next to its text, line by line, with a mark at the lines that Loghi is unsure of.
- **Search**: also with reading errors and old spellings.
- **Find names**: your own list, or everybody in a family tree at once, in all books.
- **Correct**: one line at a time, very large, with the keyboard. Checked lines can train a better reading model.
- **Read**: a queue that lets Loghi read whole books, and goes on after a stop or a crash.
- **Add books**: from a folder, or from Tresoar, the Frisian archive. Books that Loghi read before can be used as they are.
- **Share**: an optional [server mode](deploy/SERVER-MODE.md) shows books to others behind a login.

Your scans stay on your own computer and are never changed.

> [!IMPORTANT]
> Text read by Loghi is a pointer. A find only counts after it has been read on the scan itself.

<a id="starting"></a>

## Starting and stopping
You need [Python 3.10 or newer](https://www.python.org/downloads/). Docker and Loghi are only needed for reading books.

1. Download `loghi-studio-<version>.zip` from the [latest release](https://github.com/stiensnet-beep/loghi-studio/releases/latest)
   and unpack it.
2. Windows: double-click `start_loghi_studio.bat`. macOS and Linux: run `./start_loghi_studio.sh`. Your browser opens
   http://127.0.0.1:8771/.
3. Open the tab Collections and add a folder that holds one sub-folder with scans (JPG) for every book.

Stop it with `stop_loghi_studio.bat` or `./stop_loghi_studio.sh`. Step by step, with an example of the folders:
[Getting started](docs/getting-started.md).

<a id="1-what-is-needed"></a><a id="3-the-models"></a>

## Installing Loghi for reading books
Loghi-studio holds no Loghi and no models. To let it read books you install Docker, three Loghi images (about 15 GB) and two
models: [Installing Loghi, step by step](docs/installing-loghi.md). The tab Check shows what is still missing.

| | Viewing, searching, correcting | Reading books |
|---|---|---|
| Windows 11 | Yes | Yes |
| Linux, Intel or AMD | Yes | Yes, but tried on a small scale only |
| Mac, Intel | Yes; only the automatic tests have run | Never tried |
| Mac, Apple silicon | Yes; only the automatic tests have run | No |

Reading runs on the processor. Reading on an NVIDIA card is
[experimental](docs/reading-books.md#reading-on-a-graphics-card-experimental) and off by default; on the one laptop where it was
tried it was 2.7 times as fast.

<a id="books-that-loghi-has-read-before"></a>

## Documentation
| Page | About |
|---|---|
| [Getting started](docs/getting-started.md) | download, start, your first collection |
| [Installing Loghi](docs/installing-loghi.md) | Docker, the images, [the models](docs/installing-loghi.md#3-the-models) |
| [The tabs](docs/using-loghi-studio.md) | what every part of the program does |
| [Reading books](docs/reading-books.md) | the queue, and [books that Loghi has read before](docs/reading-books.md#books-that-loghi-has-read-before) |
| [Checking and correcting lines](docs/correcting.md) | the Correct tab, the training set, a copy in a private repository |
| [The name finder](docs/name-finder.md) | lists of names, importing a family tree |
| [Accessibility](docs/accessibility.md) | keyboard keys, screen reader, contrast |
| [Troubleshooting](docs/troubleshooting.md) | messages and what to do about them |
| [Known limits](docs/known-limits.md) | what was not tried, and what does not work |
| [Server mode](deploy/SERVER-MODE.md) | showing books to others behind a login |
| [What we measured](docs/FINDINGS.md) | enlarging scans, models, fine-tuning, speed |
| [How the program is built](docs/architecture.md) | the files, the data and the tests |

## Upgrading and backup
- **Upgrading:** from version 1.2 on, use the button in the tab Check. From an older version:
  [by hand](docs/upgrading-and-backup.md#a-new-version-by-hand). What changed is in the [changelog](CHANGELOG.md).
- **Backup:** copy the folder `settings` now and then to another disk. It holds your collections, your lists of names and the
  lines you checked. More in [Upgrading and backup](docs/upgrading-and-backup.md).

## Help and contributing
- A question, a problem or an idea? [Open an issue](https://github.com/stiensnet-beep/loghi-studio/issues/new/choose). Dutch is
  fine too.
- Did you try Loghi-studio? A [trial report](https://github.com/stiensnet-beep/loghi-studio/issues/new?template=2-trial-report.yml)
  is very welcome, also when it simply worked. Linux, Macs and NVIDIA cards are what we know least about.
- Do you want to help? See [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md).
- A security problem? Please do not open an issue; see [SECURITY.md](SECURITY.md).

## Licence and credits
Loghi-studio is under the [MIT licence](LICENSE). Idea, design and testing: Johan Dijkstra. The code was written by Claude
Fable 5.2 (Anthropic), working with him.

- Loghi is made by the [KNAW Humanities Cluster](https://github.com/knaw-huc). Loghi-studio is not a product of, and not
  connected with, the KNAW Humanities Cluster.
- Loghi and the models have their own licences: see [Credits and licences](docs/credits.md).
- The pictures show a scan of the Nationaal Archief (VOC, 1.04.02) with text of the GLOBALISE ground truth
  (doi:[10.34894/IQ0YMT](https://doi.org/10.34894/IQ0YMT)); they are under
  [CC-BY-SA-4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- Do you use Loghi-studio in research? GitHub shows how to cite it under "Cite this repository" ([CITATION.cff](CITATION.cff)).
