# Contributing to Loghi-studio

Thank you for wanting to help. You do not have to write code for it: a report of how it went on your computer is worth just
as much. English and Dutch are both fine. Everybody who takes part keeps to the [code of conduct](CODE_OF_CONDUCT.md).

## Ways to help
- **Tell how it went.** Send a [trial report](https://github.com/stiensnet-beep/loghi-studio/issues/new?template=2-trial-report.yml),
  also when it simply worked. We know least about Linux, Macs, NVIDIA cards and screen readers.
- **Report a problem** with a [bug report](https://github.com/stiensnet-beep/loghi-studio/issues/new?template=1-bug-report.yml).
- **Propose something** with a [feature request](https://github.com/stiensnet-beep/loghi-studio/issues/new?template=3-feature-request.yml).
- **Read the Frisian texts.** They were not checked yet by someone who writes Frisian.
- **Improve the documentation.** The pencil on GitHub is enough for a small change.

A security problem does not belong in an issue: see [SECURITY.md](SECURITY.md).

> [!CAUTION]
> Do not put scans or text online that you may not share, for example scans from FamilySearch. That goes for issues and
> pull requests too.

## Changing the code
For anything larger than a small repair, please open an issue first. That way nobody does work that is under way already or
does not fit.

### Setting up
There is nothing to build and nothing to install besides Python 3.10 or newer.

```
git clone https://github.com/stiensnet-beep/loghi-studio.git
cd loghi-studio
python server.py 8771
```

To leave your own settings alone while trying things, point `LOGHI_STUDIO_SETTINGS`, `LOGHI_STUDIO_CACHE` and
`LOGHI_STUDIO_TRAINING` to other folders. How the code is divided is in [How the program is built](docs/architecture.md).

### What a change has to keep to
- **Python's standard library only.** Pillow is the one optional addition.
- **Scans, PageXML and text of a book are never changed or removed.** Adding and reading only add files.
- **Accessible.** Everything works with the keyboard, every field has a label, and meaning is never carried by colour alone.
- **Three languages.** English is the source. Put the Dutch and Frisian text in `lang/translations.json` and run
  `python tools_i18n_build.py`. No Frisian? Say so in the pull request, then we look for it together.
- **No private data.** No scans, no names of living people, no paths of your own computer.

### Tests
```
python -W ignore -m unittest tests.test_server
```

- Docker is replaced by a fake, and your own books are not touched. With Pillow installed all tests run.
- Add a test for what you change. For a repair: one that fails without it.
- GitHub runs the tests on Windows, Linux and macOS as well.

### The pull request
1. Make a fork and a branch for one subject.
2. Say what changes for the user and why, and on which system you tried it.
3. The maintainer looks at it, and may take it over in an adapted form. You are then named in the
   [changelog](CHANGELOG.md).

By sending a pull request you agree that your work comes under the [MIT licence](LICENSE) of the project. Code made with the
help of AI is welcome, as long as you understand it and tried it yourself; please mention it.
