# Installing Loghi for reading books

Loghi-studio holds no Loghi and no models. Reading books needs Docker, three Loghi images and two models. Everything
else in Loghi-studio works without them.

1. [What is needed](#1-what-is-needed)
2. [The Docker images](#2-the-docker-images)
3. [The models](#3-the-models)
4. [Telling Loghi-studio where the models are](#4-telling-loghi-studio-where-the-models-are)
5. [Checking the installation](#5-checking-the-installation)

## 1. What is needed

### Computer
| System | Reading books |
|---|---|
| Windows 11 with [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) | Works. Loghi-studio is made and used on this system. |
| Linux with [Docker Engine](https://docs.docker.com/engine/install/), Intel or AMD processor | Tried by the maker with three scans only, in a Linux container; a user tried it on Ubuntu 24.04 ([issue 1](https://github.com/stiensnet-beep/loghi-studio/issues/1)). |
| Mac with an Intel processor | Never tried. The makers of Loghi say that Macs are not supported. |
| Mac with an M processor (Apple silicon) | Does not work: the Loghi images are made for Intel and AMD processors (linux/amd64) only. |

- The makers of Loghi say that Loghi works best on Linux, and that Windows with WSL is "not the recommended approach".
- On Linux the Loghi containers run as your own user, as Loghi's own scripts do, so everything they write in the book folder
  belongs to you. Your user must be allowed to use Docker (group `docker`).
- Reading runs on the processor (CPU), which is slow; the tab Queue shows the expected finishing time. For an NVIDIA card see
  [Reading on a graphics card](reading-books.md#reading-on-a-graphics-card-experimental).

### Disk
About 15 GB of download for the images (unpacked they take more), 0.6 GB for the two models below, and room for the books.

### Memory
- The queue starts the two heavy steps with `-m 16g --shm-size 8g`. These are upper limits, nothing is set aside.
- With the WSL 2 backend Docker Desktop gets half of the memory of the computer by default, so on a computer with 16 GB
  Loghi can use 8 GB at most.
- The maker tried it on a computer with 32 GB only; what Loghi needs at least was not measured.
- To give Docker more on Windows: make the file `%UserProfile%\.wslconfig` with the two lines below (12 GB is an example),
  run `wsl --shutdown` and start Docker Desktop again ([Microsoft on .wslconfig](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)).

  ```
  [wsl2]
  memory=12GB
  ```

## 2. The Docker images
Start Docker Desktop, open PowerShell (on Linux: a terminal) and run:

```
docker pull loghi/docker.laypa:2.3.2
docker pull loghi/docker.htr:2.3.2
docker pull loghi/docker.loghi-tooling:2.3.2
```

- The downloads are about 8.9, 4.9 and 1.2 GB. Loghi-studio uses exactly version 2.3.2.
- The tab Check has a button that downloads the images that are missing.
- If you skip this step, the first book in the queue fetches the images by itself and shows no progress: the book seems to
  stand still for a long time.

## 3. The models
Make one folder for the models on a disk of the computer itself, not on a network share: for example `C:\loghi\models`.
Every model is a folder in it. The makers of Loghi share their models on
[SURFdrive](https://surfdrive.surf.nl/files/index.php/s/YA8HJuukIUKznSP). The links below download one model as a zip file.

### The line-finding model (needed)
[baseline2.zip](https://surfdrive.surf.nl/public.php/dav/files/YA8HJuukIUKznSP/laypa/general/baseline2?accept=zip)
(0.46 GB). The folder must have exactly the name `baseline2` and hold `config.yaml` and `model_best_mIoU.pth`.
Licence: MIT, Stefan Klut (file `LICENSE` in the folder).

### A reading model (at least one)
Two that fit, both MIT, Rutger van Koert (file `LICENSE` in the folder):

- [republic-recommended-batch-8-2024-06-16.zip](https://surfdrive.surf.nl/public.php/dav/files/YA8HJuukIUKznSP/loghi-htr/republic-recommended-batch-8-2024-06-16?accept=zip)
  (0.12 GB): Dutch handwriting of the 17th century and Dutch print of the 18th century.
- [generic_new_17_2023_05_25_4channel.zip](https://surfdrive.surf.nl/public.php/dav/files/YA8HJuukIUKznSP/loghi-htr/generic_new_17_2023_05_25_4channel?accept=zip)
  (0.40 GB): many languages and centuries; larger and slower.

A reading model is a folder with `config.json`, `model.keras` and `tokenizer.json` (or `charlist.txt`, the older form of the
list of characters, which Loghi turns into a `tokenizer.json` by itself). The default is the model used last; before that,
the first whose name starts with `republic-recommended`, otherwise the first by name.

### Unpacking
- Unzip each file into the models folder. The zip holds a folder with the right name, so nothing has to be renamed.
- Check that the files are directly in `C:\loghi\models\baseline2\` and not one folder deeper (`baseline2\baseline2\`),
  which is what "Extract all" of Windows makes.
- The name of a model folder may hold letters, digits, `_`, `-` and `.`; no spaces.

### Models that you have somewhere else
They do not have to be copied: make a link in the models folder to the folder of the model. The name of the link is the
name of the model.

- Windows, in a command window: `mklink /J C:\loghi\models\mymodel D:\elsewhere\mymodel`
- Linux: `ln -s /elsewhere/mymodel /home/me/loghi/models/mymodel`

### Models that do not work as they are
- `generic-2023-02-15` (the suggestion in the README of Loghi), `float32-generic-2023-02-15` and
  `republic-2023-01-02-base-generic_new14-2022-12-20` have no `config.json` on SURFdrive. Loghi-studio does not list them.
- The folder `loghi-legacy` holds models for Loghi 2.2.15 and older.
- The GLOBALISE model (doi:[10.34894/HHM4TE](https://doi.org/10.34894/HHM4TE), CC-BY-4.0, see [Credits](credits.md)) is
  not for a first installation. It is published in the older format (`saved_model.pb`), and the makers say that Loghi 2.2.16
  and newer need a `model.keras`. Convert it first with
  [convert-v2-to-v3](https://github.com/knaw-huc/loghi-htr/tree/master/utils/convert-v2-to-v3) of loghi-htr.

## 4. Telling Loghi-studio where the models are
1. Open the tab Queue.
2. Under Settings, type the folder in the field "Folder with the Loghi models" (`C:\loghi\models`).
3. Choose "Save settings". A folder that does not exist is refused.

A folder `loghi\models` next to the folder of Loghi-studio is filled in by itself at the first start.

It worked when the list "Reading model" holds the names of your reading models and the tab Queue shows no line about
models above the list. The lines it can show are explained in [Troubleshooting](troubleshooting.md#reading-books).

## 5. Checking the installation
The tab Check ("Controle" in Dutch) shows what is present and what is missing: Docker, the three images, the models folder
and the models. It also looks for a new version of Loghi-studio, offers to bring Pillow up to date, and says so when the
Python on the computer no longer gets security fixes.

Next: [Reading books](reading-books.md).
