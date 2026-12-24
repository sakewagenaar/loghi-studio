# Reading books

This page is about the tab Queue. It needs Docker, the Loghi images and the models: see
[Installing Loghi for reading books](installing-loghi.md).

## Books that Loghi has read before
Did you work with Loghi before Loghi-studio? Then your books do not have to be read again.

1. In the tab Collections, add a collection for the folder that holds the books: one sub-folder with scans (jpg files) for
   every book, and in it the folder `page` that Loghi made.
2. Loghi-studio says how many of the books have been read before. Choose "Go to taking over the text", or open the tab Add.
3. Choose "Take over the text of all ... books", or one book at a time.

What happens then:

- Loghi-studio makes the text files in a folder `txt` next to `page`. After that the books can be searched, and the name
  finder looks at them.
- The scans are not copied, and nothing that is there already is replaced.
- Scans without text stay on the list to be read. With a reading model chosen at the top of the tab Add they go straight
  into the queue.
- You can stop the job, and choose it again later for the other books.
- Only text in the lines of text regions can be taken over. A scan whose text is in a table is left to be read.

Adding a new book from a folder with scans can take text along in the same way: PageXML files of Loghi or Transkribus in a
sub-folder `page`, with the same names as the scans.

## How the queue reads a book
- A book is read in chunks of 20 scans (adjustable). Each chunk goes through the six Loghi steps in Docker, in a work folder
  of its own; the result is then moved into `page/` and `txt/` of the book.
- After a stop, a crash or a reboot, only the chunk that was running is read again.
- When a Loghi step fails on a chunk, the chunk is halved until the scan that causes it is found.
- A scan that fails is tried once more and skipped after the second failure. Skipped scans are listed in
  `.loghi-studio.json` in the book folder and can be tried again on request.
- Pausing freezes the running container (`docker pause`); resuming continues exactly there.
- Containers are named `loghi-studio-*`. While another Loghi run is active on the computer, or while Docker is not running,
  the queue waits and continues by itself.
- The output of Loghi is kept per book in `cache/logs/`.

## Small writing: enlarging the scans
On small writing Loghi finds many more lines when the scans are enlarged first. This needs Pillow (button in the tab Check).

- In the tab Queue, under "What to read", choose "All scans again, enlarged when the scans are small". Books with scans of
  about 4,000 dots or more on the longest side are then read as they are; books with smaller scans are enlarged twice.
- "The scans that have not been read yet" reads the scans as they are.
- The measurements, and where enlarging hurts, are in [FINDINGS.md](FINDINGS.md), sections 1 and 6.

## Settings
| Setting | Meaning |
|---|---|
| Threads by day | More threads is faster, but leaves less of the computer for other work. A change takes effect at once. |
| Threads from 23:00 to 07:00 | 0 means the same as by day. |
| Scans per chunk | 20 by default. |
| Disk space that must stay free | In GB, 25 by default. Adding books stops before the disk is fuller than this. |
| Graphics card | Off by default; see below. |
| Folder with the Loghi models | See [The models](installing-loghi.md#3-the-models). |

## Reading on a graphics card (experimental)
> [!NOTE]
> This was tried on one computer so far, and nobody has tried it on Windows yet. That is why it is off until you switch it
> on.

Finding and reading the lines can run on an NVIDIA card. sakewagenaar tried it on a Linux laptop with an RTX 5070 of 8 GB
([the report](https://github.com/stiensnet-beep/loghi-studio/pull/2#issuecomment-8039867450)):

| 417 scans of 2000 x 1382 dots, enlarged twice | Time | A scan |
|---|---|---|
| On the processor | 38 minutes | 5.5 seconds |
| On the card | 14 minutes | 2.0 seconds |

The text was as good, with only very small differences. Scans of 4713 x 3672 dots gave no trouble with the memory of the
card either.

To try it yourself:

1. Prepare the computer.
   - Windows: the newest driver from NVIDIA, `wsl --update`, and Docker Desktop with the WSL 2 backend
     ([Docker on graphics cards](https://docs.docker.com/desktop/features/gpu/)).
   - Linux: the driver of NVIDIA and the
     [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
2. Switch it on: tab Queue, Settings, "Graphics card".
3. Look in the tab Check: it says whether Docker can reach the card.
4. Compare the text of a few scans with what the processor makes of them, before you rely on it. Loghi-studio cannot see
   that a card reads worse than the processor.

What the card cannot do (too little memory, a driver that fails) is done again with the processor, so no scan is lost.
Loghi cannot use cards of AMD or Intel.

Did you try it? Please tell us with a
[trial report](https://github.com/stiensnet-beep/loghi-studio/issues/new?template=2-trial-report.yml), also when it
simply worked.
