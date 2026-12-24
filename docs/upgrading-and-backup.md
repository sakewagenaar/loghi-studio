# Upgrading and backup

## What is yours
| Folder in the program folder | Holds | Can it be made again? |
|---|---|---|
| `settings` | the collections, the lists of names, the reading queue and the checked lines (`settings/corrections`) | **No.** Keep a copy. |
| `cache` | the search index, the hits, the logs of Loghi | Yes |
| `training` | training sets made from the checked lines | Yes |

The scans and the text that Loghi read stay in the folders of the collections. Loghi-studio never puts them in the program
folder.

## Backup
Copy the folder `settings` now and then to another disk or a USB stick. The checked lines in `settings/corrections` are work
of people and cannot be made again. The tab Check shows where the folder is.

With git it can go by itself: [A copy of the checked lines in a private repository](correcting.md#a-copy-of-the-checked-lines-in-a-private-repository).

## A new version, with the button
This works from version 1.2 on. Open the tab Check. When it opens, Loghi-studio asks GitHub, at most once a day, whether
there is a newer release ("Look for a new version now" asks at once), and shows what is new in it. The button "Update to
version ..." then does the rest:

1. It downloads the ZIP file of the release and checks it: size and checksum as GitHub gives them, and every name inside it.
2. It replaces the program files. The files that are replaced go to `cache/update/backup-<version>-<time>` first; `settings`,
   `cache` and `training` are never written to by the new files.
3. Loghi-studio stops and starts again, and the page reloads by itself. When the new version does not start, the earlier
   files are put back and the earlier version is started again. What happened is in `cache/update/update.log`.

Good to know:

- The button is not offered while Loghi is reading a book, in server mode, in a container, or in a working copy made with git
  (use `git pull` there).
- Looking for a new version sends nothing but the usual request: no names of collections or books.
- The Loghi images are not replaced by the button. A release of Loghi-studio names the version of Loghi it was tested with,
  and the tab Check offers to download those images when they are missing.
- Python is not replaced either. Install a newer Python yourself when the tab Check advises it.

## A new version, by hand
Also for those who come from a version before 1.2.

1. Stop the old copy with `stop_loghi_studio.bat`.
2. Unpack the new version into a new folder next to the old one (for example both in `Downloads` or both on the Desktop).
3. Start the new copy. At its first start it finds the settings of the old copy next to it and asks whether to copy them.
   Answer yes: the collections, lists and checked lines are then in the new copy. The old copy is not changed.
4. When everything works, the old copy may be removed.

When the old copy is somewhere else, copy its folder `settings` into the new program folder yourself, before the first start
of the new copy.
