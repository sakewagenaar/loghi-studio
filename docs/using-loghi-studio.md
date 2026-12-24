# The tabs

A tour of five minutes shows every part of the program, spoken in English, with English and Dutch subtitles:
[Loghi-studio: a tour in five minutes](https://youtu.be/SSV0_vSq7M4) (on YouTube).

The interface is in English, Dutch and Frisian; choose the language at the top of the page.

> [!IMPORTANT]
> Text read by Loghi is a pointer. A find only counts after it has been read on the scan itself.

## View
The scan next to the text that was read, line by line.

- Unsure lines get the tag `[?]` (unsure) or `[??]` (very unsure); hits of the name finder get the name as a tag.
- Drag a box over a piece of the scan (key S, or Shift while dragging) to see only the text of that piece.
- Print or save as PDF: the scan beside its text (landscape), or line by line with each line of the scan above its text
  (portrait); with a chosen piece only that piece. The sheet names the source, says that the text was read by the computer,
  and says "for own use only" for collections with private scans.

![The tab View: the scan next to the text that was read](screenshots/view.png)

## Correct
Check a line against the scan. The line is shown cut from the scan, very large, above a field with the text. Every checked
line is a training line for a better reading model. See [Checking and correcting lines](correcting.md).

![The tab Correct: one line of the scan, very large, above a field with its text](screenshots/correct.png)

## Search
Five ways of searching: loose, fuzzy (reading errors), names in old spellings, literal, or a regular expression. With an
index of names made by people (field `index` of the collection) the deeds that name the person are listed first.

![The tab Search: hits with a piece of the scan](screenshots/search.png)

## Name finder
Your own lists of names. Loghi-studio searches for them in the background and shows the hits per person. Many names can be
imported at once, for example the people of a family tree; all hits can be downloaded as CSV. See
[The name finder](name-finder.md).

## Progress
How far every collection is, in words and numbers, with a table of all books.

## Add
Add a book from a folder with scans, or download it from Tresoar (finding aid number and inventory number). Optionally the
book goes straight into the reading queue.

Text of an earlier reading by Loghi or Transkribus can come along. See
[Books that Loghi has read before](reading-books.md#books-that-loghi-has-read-before).

## Queue
The books that Loghi has to read, one at a time. Change the order, pause and resume, choose the reading model per book, set
the number of threads, and see the expected finishing time. See [Reading books](reading-books.md).

## Collections
Add, change and remove collections, with a folder chooser. Removing a collection from the list never deletes anything from
the disk. A collection can be marked as "for own use only": its scans never go into a training set to share, and it is not
shown in server mode.

## Check
What is present and what is missing on this computer, and the button for a new version. See
[Checking the installation](installing-loghi.md#5-checking-the-installation) and
[Upgrading and backup](upgrading-and-backup.md).

## Accounts and My password
Only in [server mode](../deploy/SERVER-MODE.md).
