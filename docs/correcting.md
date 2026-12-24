# Checking and correcting lines

The tab Correct shows one line of the scan, very large, above a field with the text that Loghi read. Enter saves and goes to
the next line. A line that was read right is saved as it is.

## The order of the lines
- **Reading order**: from the first line of the book to the last.
- **Unsure lines first**: the lines Loghi is least sure of.
- **Lines that two readers read differently**: when a second reading of the book is at hand. Where the two differ, at least
  one is wrong.
- **Names that were nearly read right**: when the collection has an index of names made by people (field `index`). The names
  of the deed on the scan are then shown as a help; the scan decides, not the index.

## What is kept
- The scans, the PageXML and the text files of Loghi are never changed. Every checked line is one line in
  `settings/corrections/<collection>/<book>.jsonl`: what Loghi read, what is written, who, when, and the place of the line on
  the scan. Entries are only added; withdrawing a check adds an entry too.
- View, Search and the name finder show the checked text, with the tag `[corrected]`, `[checked]` (right as read) or
  `[unreadable]`. A check stays with its line when the scan is read again.
- Characters that the reading model does not know (its `tokenizer.json` or `charlist.txt`) give a warning while typing.
- "Letters Loghi read wrong" in the table is the letter error rate of Loghi on the checked lines.

The keyboard keys are in [Accessibility](accessibility.md#keys-in-the-tab-correct).

## The training set
The button "Make the training set" (own computer only) makes `training/<collection>/` with:

- `gt/`: scans and PageXML with only the checked lines. A scan that was read enlarged goes in enlarged.
- `lines/`: line images cut by Loghi's own `MinionCutFromImageBasedOnPageXMLNew`, in Docker.
- `training_all.txt`, `training_all_train.txt` and `training_all_val.txt`: lists with `<path><tab><text>`, the format of
  `scripts/htr-train-pipeline.sh` of Loghi.

The folder is made again from all checks each time. A collection can be marked "scans for own use only" (FamilySearch, for
example): its training set gets the file `OWN-USE-ONLY.txt` and must not be shared.

That checked lines make a better reading model is the aim, not yet a result: see [FINDINGS.md](FINDINGS.md).

## A copy of the checked lines in a private repository
Checked lines are work of people and cannot be made again, so keep a copy of them. Copying the folder `settings` to another
disk is enough ([Backup](upgrading-and-backup.md#backup)). Those who work with git can have Loghi-studio do it:

1. Use a **private** repository of your own. Checked lines can hold text of scans that may not be shared; that is why the
   public code lets git ignore the folder `settings` as a whole.
2. Take `settings/corrections/` out of `.gitignore` there.
3. Make the file `settings/git_backup.on`.

The server on the own computer then commits that folder by itself, ten minutes after the last check and once when it starts,
and pushes the branch. Every commit of the branch that was not sent yet goes along. The tab Correct says when the last
copy was made, or why it failed.

## Working with more people
In [server mode](../deploy/SERVER-MODE.md) the admin and accounts with the role `corrector` may check lines; a viewer may
not. Two correctors in one book never get the same next line, and a line that somebody else saved meanwhile is not replaced
unseen.
