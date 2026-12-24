# Troubleshooting

Start with the tab Check: it lists what is missing on this computer and says what to do about it. The messages below are
given in English; the Dutch and Frisian interface says the same in its own words.

## Starting
**"Loghi-studio needs Python 3.10 or newer, and it was not found on this computer."**
Install Python from [python.org](https://www.python.org/downloads/). On Windows, tick "Add python.exe to PATH" while
installing. Then start again.

**"Port 8771 is in use by another program."**
Start on another port, for example `start_loghi_studio.bat 8772`.

**"Another copy of Loghi-studio already runs on port 8771."**
Stop that copy first with its own `stop_loghi_studio`, then start this one.

**"Loghi-studio did not answer within ... seconds."**
It may still be starting. Try the address in a moment, or look in the file that the message names (`cache/server.err`).

**The collections are gone after putting a new version in place.**
The settings are in the folder `settings` of the old copy. See
[A new version, by hand](upgrading-and-backup.md#a-new-version-by-hand).

## Books and scans
**A collection shows no books.**
A collection is a folder with a sub-folder for every book. When the scans are in the folder of the collection itself, put them
in a sub-folder, or choose the folder above it in the tab Collections.

**Some scans are not shown.**
The name of a scan may hold letters, digits, dots, hyphens and underscores, but no spaces or brackets. The tab Check names the
books with such scans. Only JPG files are shown.

**A book that Loghi read can be viewed, but not searched.**
Loghi read it outside Loghi-studio. See
[Books that Loghi has read before](reading-books.md#books-that-loghi-has-read-before).

**"The image server of Tresoar cannot be reached."**
Try again later. Adding the same book again fetches only the scans that are missing.

**"Not enough disk space ..."**
Loghi-studio keeps 25 GB free by default. You can change that in the tab Queue, under Settings.

## Reading books
**"Docker is not running."**
Start Docker Desktop, or on Linux `sudo systemctl start docker`. The queue continues by itself.

**"This user may not use Docker."** (Linux)
Add your user to the group `docker`, then log out and in again.

**"Waiting: another Loghi run (not started by Loghi-studio) is active on this computer."**
A Loghi container is running that this copy of Loghi-studio did not start. The message names it. If you do not need it, stop it
with `docker stop <name>`; the queue then continues.

**"The folder with the Loghi models is not set or does not exist."**
See [Telling Loghi-studio where the models are](installing-loghi.md#4-telling-loghi-studio-where-the-models-are).

**"The line model (baseline2) is missing in the models folder."**
Check that the files are directly in `baseline2` and not one folder deeper. See
[Unpacking](installing-loghi.md#unpacking).

**"There is no reading model in the models folder."**
The tab Check says for every folder why it was skipped. A reading model needs `config.json`, `model.keras` and
`tokenizer.json` or `charlist.txt`.

**The first book seems to stand still.**
The queue may be downloading the Loghi images (about 15 GB). The tab Check shows whether they are there.

**Loghi stops on large scans.**
Docker may have too little memory. See [Memory](installing-loghi.md#memory).

**Some scans were skipped.**
A scan that fails twice is skipped, and can be tried again in the tab Queue. The output of Loghi is in `cache/logs/`.

**Loghi finds few lines in small writing.**
Install Pillow (button in the tab Check) and read the book again enlarged. See
[Small writing](reading-books.md#small-writing-enlarging-the-scans).

## Still stuck?
See [where to get help](../.github/SUPPORT.md). Please add what the tab Check says.
