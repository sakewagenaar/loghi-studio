# Changes

Version numbers: 0.x was beta (trial version). 1.0 came when adding, the queue and automatic starting worked and had been
tested, on Windows and on Linux.

## 1.4.1 (24 Dec 2026)
Reading on an NVIDIA graphics card has been tried on a real card, and it works. The documentation is new. Apart from the
texts the program is the same as 1.4.0.

- The words "not tested" are gone from the choice of the graphics card, the tab Check and the documentation. sakewagenaar
  tried it on a Linux laptop with an RTX 5070 of 8 GB (pull request 2): 417 scans took 14 minutes instead of 38, the text
  was as good, and the memory of the card was enough. Thank you! It stays experimental and off by default, because
  nobody has tried it on Windows or on another card yet.
- The README is short now. The details moved to pages of their own in `docs`, with new pages for troubleshooting, the
  keyboard keys and the known limits. Links to the old places in the README still work.
- New: forms for a bug report, a trial report and a feature request, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`
  and `CITATION.cff`.
- A small test looks for links in the documentation that lead nowhere.

## 1.4.0 (24 Dec 2026)
Books and models that were there before Loghi-studio are easier to use. All of it comes from sakewagenaar, who tried
Loghi-studio on Ubuntu with books read by Loghi itself (issue 1 and pull request 3). Thank you!

- Add: with a folder of scans the text of an earlier reading can come along ("Also take over the text of an earlier
  reading"): PageXML files in a subfolder `page`, as Loghi and Transkribus leave them. Scans that have text do not
  have to be read again; with a reading model chosen, only the other scans go into the queue. A file without text that
  can be taken over (never read, or with text in a table) leaves its scan to be read, and the message says how many
  there were. A page without lines only counts as an empty page when Loghi itself looked at it in a finished reading.
- Add: a book in a folder of the collection that Loghi has read outside Loghi-studio could be viewed, but not
  searched. The part "Text that Loghi made outside Loghi-studio" lists such books (it is only there when there are any)
  and makes the text files from the PageXML, for one book or for all of them at once. No scans are copied, and text that
  is there already is never replaced. After adding a collection Loghi-studio says when there are such books in it.
- Fixed: a reading model without `charlist.txt` was refused ("no charlist.txt"), although Loghi does not need that file
  when there is a `tokenizer.json`. Now one of the two is enough.
- A model folder may be a link to a folder somewhere else (README, "The models"), so models do not have to be copied.
- Queue: "Waiting: another Loghi run ..." now names the container that is running and how to stop it.
- Fixed: a message of several sentences in the tab Add is now translated to the end in Dutch and Frisian.
- Fixed: the name of a book that is added may not end with a dot; Windows drops that dot, so it could be another book.

## 1.3.0 (24 Dec 2026)
A Tresoar book whose first scan is missing can be added again, and there is an untested trial of reading on an
NVIDIA graphics card, which is off until you switch it on.

- Fixed: adding a book from Tresoar: a book whose first scan is missing at Tresoar is no longer called "not online".
  The first four scans are tried before that (Wonseradeel 13-43 inv. 4, 7, 126 and 127 start at scan 2). The
  missing scan is named in the message, like any other gap in the numbering.
- Experimental and not tested on a real card: reading on an NVIDIA graphics card. It is off by default; switch it
  on in the tab Queue, under Settings, "Graphics card". While it is off nothing is started on the card and reading
  works as in 1.2. When it is on, Loghi-studio tries whether a Loghi container can use the card, and if so finds
  and reads the lines on it; cutting and merging stay on the processor. A step that fails on the card is done
  again with the processor, and after two failures in a row that step stays there. The tab Check shows the card
  and what to do when Docker cannot reach it. Compare the text of a few scans with that of the processor before
  you rely on it. Reports from people with such a card are very welcome (Issues on GitHub).
  Thanks to sakewagenaar, whose pull request 2 does much the same: from it come the two memory settings that a
  laptop with an RTX 5070 (8 GB) needed. This version itself has not run on that laptop.

## 1.2.0 (19 Dec 2026)
Loghi-studio can look for a new version and put it in place itself, and a book that broke off while it was
added can be finished. The update button starts to work from this version on: coming from 1.1 or earlier,
put this version in place by hand once (README, "Upgrading and backup").

- Check: Loghi-studio looks for a new version. When the tab Check opens it asks GitHub, at most once a day,
  whether there is a newer release, shows what is new, and names it on Home. The button "Update to version ..."
  downloads the release, checks it (size, checksum, every name in the ZIP file), replaces the program files and
  starts Loghi-studio again; the page reloads by itself. The files that are replaced are kept in
  `cache/update`; when the new version does not start, they are put back and the earlier version runs again.
  `settings`, `cache` and `training` are never written to. Not while Loghi is reading, not in server mode, not in
  a container and not in a working copy made with git. Tried on Windows and on Linux, with a release that
  works and with one that does not start; on macOS only the tests have run.
- Check: when the Python package index has a newer Pillow (one that fits the Python of the computer), a button
  brings Pillow up to date.
- Check: the line about Python says "look at this" when its series no longer gets security fixes (3.10 since
  October 2026), and how to get a newer one. Loghi-studio cannot replace the Python it runs on itself.
- The version of Loghi stays the one a release of Loghi-studio was tested with; the images are not followed
  to the newest by themselves, because a new Loghi can read differently or refuse a model.
- Add: a book whose download or copy broke off can be added again, as the message already said. Until now that
  was refused ("Book ... already exists in this collection"). Adding the same book again (same collection, same
  name, same source) fetches only the scans that are still missing, at the size of the scans that are there.
- Add: a scan that Tresoar itself does not have (a gap in the numbering) no longer counts as a failed scan. The
  book is finished and the message names the scan ("Scan 154 is not online at Tresoar"). Before, such a book
  could never be finished and did not go into the reading queue by itself.
- Add: a gap in the numbering, or network trouble while the scans are counted, could cut a book short without
  a word. The count now looks past a gap of up to three scans, and network trouble stops the job with a message.

## 1.1.0 (15 Dec 2026)
The View tab can print a scan with its text, or save it as a PDF.

- View: "Print or save as PDF". The scan beside its text on a landscape A4, or line by line (each line of the scan
  above its text, on a portrait A4). With a chosen piece only that piece goes on the sheet. The sheet names the
  collection, book and scan, says that the text was read by the computer and only counts after reading on the
  scan, marks the lines checked by a person and the unsure ones, and says "for own use only" for scans that are
  private. The browser's print window makes the PDF; nothing new is needed on the server.

## 1.0.0 (14 Dec 2026)
The first version that is not a trial version. Since 0.8.0-beta: two rounds of review by Fable 5.2 put to work,
Linux supported and tried with a whole book, a Mac with an M processor told plainly that reading does not work
there, Pillow recommended with a button to install it, and tests on GitHub for Windows, Linux and macOS.

- Pillow is now recommended plainly: Home says so while it is missing, the tab Check explains why (small scans
  read enlarged gave about half more text in small writing) and has a button "Install Pillow" (pip, for the
  Python that runs Loghi-studio; no restart needed; on Linux with a locked Python it says to use the package
  manager). The start script gives the same tip.
- Linux: the tests pass with Python 3.10 and 3.14, as a user without root, with and without Pillow. The
  process on a port is found through /proc, so lsof is not needed.
- Check round by Fable (settings/review_fable_2026-12-14_round2.md), all points put right:
  - The tab My password could not be opened (it was missing from the list of tabs). It opens now; a test checks
    that every tab of the page is in that list.
  - stop_loghi_studio asks the server itself whether Loghi is reading, and only breaks off a book after a yes.
    Before, a slow answer from Docker could make it stop a book without asking.
  - A corrections file whose last line was torn halfway a letter with an accent no longer blocks the book.
  - The public copy gets the .bat files with Windows line ends and the .sh files as programs, so
    `./start_loghi_studio.sh` works there.
  - "Undo last save" no longer withdraws the check of another corrector who saved the line after you; the page
    says who did.
  - Two correctors who ask for the next line at the same moment always get different lines; a viewer claims none.
  - An own password must be text of at most 200 characters.
  - An address that has to wait is written to logins.log once per pause, not at every attempt.
  - Starting a new copy while an older copy runs on the port says so, instead of opening the old one.
  - Check: "1 scan" instead of "1 scans"; the .wslconfig hint only on Windows.
  - Frisian: 19 texts in better Frisian (among others "lêzen" as a noun, "downloadt", "stoppet", "jo" everywhere).
- Linux: the Loghi containers now run as the user who runs Loghi-studio (`--user`), as Loghi's own scripts do.
  Before, they ran as root, and the queue could not clear away the files they left in the book folder, so the
  next part of the book failed. Tried with three scans in a Linux container as a user without root rights:
  read, and every file belongs to that user.
- Mac with an M processor (Apple silicon): the queue and the tab Check now say plainly that reading books does
  not work there (the Loghi images are for Intel and AMD only); viewing, searching and correcting do work. An
  Intel Mac gets a note that reading was never tried there.
- Starting: `start_loghi_studio.bat` (and the new `start_loghi_studio.sh` for macOS and Linux) checks for Python
  3.10 or newer, starts Loghi-studio, waits until it answers and only then opens the browser. When it does not
  start, the window shows why (Python missing, port taken, or what the server said) instead of an empty page.
  The messages follow the language of the computer (Dutch, Frisian or English).
- Stopping: new `stop_loghi_studio.bat` / `.sh`. While Loghi is reading a book it asks first. A server that no
  longer answers is ended, but only when it is really the one of this copy that holds the port.
- Upgrading: a new version unpacked next to the old one finds the settings of the old copy at its first start
  and offers to copy them, so collections, lists of names and checked lines come along. The README has a new
  section "Upgrading and backup".
- New tab Check (on the own computer): what Loghi-studio needs and whether it is there, each line with a word
  for its state (In order, Look at this, Missing, Note): Python and Pillow, the settings folder, the
  collections, Docker (running, processor, memory it may use), the three Loghi images, the models folder, the
  line model, the reading models (and why other folders are not used), and free disk space. A button downloads
  the missing Loghi images, with progress per part. When something is missing, Home says so.
- README: a new section "Installing Loghi for reading books": what is needed and supported, the `docker pull`
  commands, where to download the line model and reading models (with their licences), the folder layout, and
  how much memory Docker gets. Written by Fable 5.2; every link was checked.
- A reading model is only offered when its folder holds `model.keras`: Loghi 2.2.16 and newer cannot read a
  model in the older format, so the book would fail.
- Correct: saving a line no longer gets slower as a book gets more checked lines. The book is no longer read
  again from the file after each save, and the letters read wrong are worked out once per line. Measured on a
  book with 4,000 checked lines: 2.7 s per save before, 0.01 s now.
- Correct: when the computer stopped while a line was being written, the next saved line was lost while the
  page said "saved". A save now starts on a line of its own, and reads the file back: when the line is not in
  it, the page says that it was not saved.
- Server mode: logins at the same time could pass the limits on wrong passwords, and many of them could use up
  the memory of the server (each test of a password takes 16 MB for a moment; 40 at once took 628 MB). A wrong
  attempt is now counted before the password is tested, and at most two passwords are tested at the same time
  (40 at once: 18 MB). When the server is too busy to test, the login page says so (503) and the attempt does
  not count. The same holds for the own password that an admin types to change accounts.
- Queue: reading a book again can now be chosen on the page, under "What to read": all scans again, enlarged
  when the scans are small, at the size of the scan, or enlarged twice (before: API only). Without Pillow the
  page says to install it, instead of "Something went wrong on the server".
- Queue: the settings can be saved while the folder with the models is still empty.
- Queue: when Docker is not installed, not running, or (Linux) the user may not use it, the queue page says so
  at the top, with what to do on this kind of computer (Docker Desktop on Windows and macOS, the docker service
  on Linux). The tab Check does the same.
- Queue: when there is no reading model, the queue page points to the tab Check, which says why each folder
  was skipped (no config.json, no charlist.txt, no model.keras, or a name that is not allowed).
- Queue: Loghi now works on copies of the scans instead of hard links to them, so a Loghi step can never change
  a scan.
- The disk space that must stay free when books are added is a setting (tab Queue, Settings; 25 GB as before).
- Adding a book from a folder: a scan whose name has a space, a bracket or another character that cannot be part
  of an address gets a name without them in the copy ("scan (1).jpg" becomes "scan_1.jpg"); the old names are
  kept in `.loghi-studio-names.json` in the book folder. Before, such scans were listed but could not be shown.
  Scans with such names that were put in a book by hand are no longer offered, and the tab Check names the books.
- A collection whose folder holds scans but no book folders now says so, with what to do, in View and in the
  tab Check (before: only "no books").
- Correct, two correctors in one book: "next line" gives a line to one of them and to nobody else for ten
  minutes. When somebody else saved a line after the page showed it, the save is refused with who saved what
  and when; pressing the button again puts the own text in its place. Before, the later save won silently.
- Server mode: everybody can choose an own password in the new tab My password (at least 12 characters; the
  other sessions end). Until then the page says the account still has the password that was given, and the
  tab Accounts shows it to the admin.
- Server mode: `settings/logins.log` keeps every login (right or wrong, with the address), logout, request
  for a new password, change of an own password and change of an account. The `Server` header no longer
  shows the versions of Loghi-studio and Python.
- `cache/server.err` is no longer emptied at every start: each start adds a line with the time and what the
  server says; at 1 MB it moves to `server.err.old`. The window of the start script shows only what this
  start said. (On Windows the automatic start at login now goes through the same `launch.py`.)
- The search index is kept as JSON instead of a pickle: a pickle can run code when it is read, so a changed
  cache file could have run code in Loghi-studio. The old `.pkl` files are removed once the new cache is
  written; the first search after the update builds the index again.
- Messages of the server (errors when adding a book, the queue, the name lists, the accounts) are now shown in
  Dutch and Frisian too; about 120 were English only. Translated with Fable 5.2.
- SERVER-MODE.md: the environment variables (`LOGHI_SHOW_PRIVATE`, `LOGHI_INSECURE`, `LOGHI_BASE`), what the
  reverse proxy should do (HSTS, a limit on requests), that sessions end at a restart, and how lines checked
  on the server get to the own computer.

## 0.8.0-beta (13 Dec 2026)
- Reading queue: `"enlarge": 1` reads a book again at the size of its scans, and `"enlarge": "auto"` chooses:
  scans of 4,000 pixels or more on the longest side are read as they are, smaller ones enlarged twice. On large
  scans enlarging cut lines into pieces and made the line finder four times as slow. (API only, as before.)
- Reading queue: the marker file of a book notes per scan with which model it was read, so a book read enlarged
  with one model can be read enlarged again with another.
- Reading queue: scans read outside the queue (by another item of the same book, or by a second computer that
  writes the progress file `laptop_chain_voortgang.txt` in the cache folder) are noticed. A waiting item shows how
  far its book is and becomes done when nothing is left; a failed or stopped item whose book was read completely
  later becomes done too.
- Reading queue: a book whose scans are on a network share gets its work folder on this computer, in the cache
  folder, because Docker cannot use a network folder.
- Correct: a new order "proposal" goes through lines for which several readings of the same scan were combined by
  voting per word; the doubtful words are marked. It only appears for books that have such proposals; the tools
  that make them are not in this repository yet. A proposal is never a training line by itself.
- Name finder: reading errors can be added by hand (the section `manual` in `reading_errors.json`); they override
  the learned counts and stay when the table is learned again. The first: a capital E at the start of a word read
  as K (Loghi read "Kelck" for Eelck).
- Server mode: `LOGHI_SHOW_PRIVATE=1` shows the collections with scans for own use only, for a server on which only
  the owner has an account. Off unless set.
- Runpod scripts: with `WATCH=1` the line finder and the reader keep looking for new books until `/vol/jobs/STOP`
  exists; a book only appears for them when all its scans are uploaded; a book that failed is not tried again in a
  loop. `tools_runpod_apply.py` can scale pages back (`--shrink`), notes the model per scan (`--model=`) and can
  work like the queue (`--like-queue`). A model's `README.txt` and `LICENSE.txt` go with it to the volume, and
  `tools_runpod_train.sh` also copies `charlist.txt` and `LICENSE.txt` of the base model.
- `docs/FINDINGS.md`: why enlarging helps and where it hurts, how the reading depends on the way lines are grouped,
  and what more threads do.

## 0.7.0-beta (23 Nov 2026)
- Name finder: opening a person now shows that person's hits. Since 0.5.0 they were written into the list of
  the Search tab instead, and after a search a person did not open at all (found while recording a demo).
- Server mode: next to the name of who is logged in there is a choice "Look as". An admin can look as a
  corrector or a viewer and go back; a corrector can look as a viewer. The server holds to the chosen role.
- Server mode: a tab Accounts for the admin. Make an account with a role, change a role, give a new
  password, remove an account. The password is made by the server, shown once and kept nowhere. Every
  change asks for the own password again. The only admin cannot be removed or lowered, and nobody removes
  or changes himself.
- Server mode: "Forgot your password?" on the login page. No e-mail is sent: the admin sees in the tab
  Accounts who asked and gives a new password. The answer is the same for a name that does not exist.
- Server mode: the admin sees the tabs Add, Queue and Collections and the training set too, with a note
  that they are switched off there because Loghi does not run on the server.
- After a third look by the other model, before this version went anywhere: the sessions of an account end
  when it is removed and when an account with that name is made (an old session came back with the role of
  the new account). The role of the admin who asks is checked again at the moment of the change. Names that
  differ only in spaces, dots or dashes count as the same. The own password has its own count: five wrong
  ones in a row end the session, and no longer keep the address from logging in. A request for a new
  password can be ignored. After a change in the list of accounts the keyboard stays where it was, removing
  waits 20 seconds for the second press, and a new password is read out once, not twice.
- A demo video of a minute and a half in `docs/video/`, with subtitles in English and Dutch.

## 0.6.1-beta (23 Nov 2026)
- Correct: what was saved last stays in sight below the buttons ("Saved just now"), with a button to
  withdraw that save (Alt+Z) and one to go back to that line. Saving always goes on to the next line; that
  was easy to miss.
- Correct: a line in which nothing was changed can no longer be saved as partly corrected (it happened by
  pressing the button twice). The buttons are now called "Save, only some words corrected" and "Next line,
  without saving".

## 0.6.0-beta (22 Nov 2026)
- After a second look by the other model: an address from which a name logged in before is not slowed down
  when strangers guess at that name; a changed role counts at once, not after the next login; in server mode
  the lists of names show nothing of a collection that is hidden; an unforeseen error is written to the log
  with the place in the code; after saving in Correct the confirmation and the next line are one message.
- After a review by another model (Claude Opus 5.5), server mode: collections with scans for own use only do
  not exist there; searching with a regular expression is off there; many wrong passwords for a name slow that
  name down for everyone but no longer lock it out (an address with five wrong attempts still waits 15
  minutes); an account made while the server runs works at once.
- A damaged PageXML file gives a plain message instead of a dropped connection; messages no longer show
  the inside of Python; a request with a negative length is refused and a silent connection ends after a minute.
- Docker containers are named after the copy that started them (`loghi-studio-<code>-...`), so two copies on
  one computer leave each other's containers alone.
- `tools_gedcom_names.py` leaves out people who may still be alive, also as relatives (`--all` writes everybody).
- The README no longer claims a light theme or a contrast of 12:1 without the button High contrast, and names
  Pillow (needed for reading a book enlarged and for the tests).
- Made ready to be shared: a licence (MIT, Johan Dijkstra), a README for others with pictures, `docs/FINDINGS.md` (what we
  measured), `deploy/SERVER-MODE.md`, and a tool in the working repository that makes the public copy and
  stops when a file still holds a private detail.
- A first start no longer looks for the folders of the first user: the list of collections starts empty
  and the tab Collections opens.
- On a first visit the page follows the language of the browser (Dutch, Frisian, otherwise English).
- The copy of the checked lines to git is now something you switch on, with the file
  `settings/git_backup.on`. Without that file nothing is committed or pushed.
- Correct: a new order, "Lines that two readers read differently", for a book that has a second reading
  (a folder `cache/second/<collection>/<book>/page/` with PageXML of another model, or the text the book had
  before it was read again). The smallest differences come first. The screen shows both texts with the
  words that differ in bold and underlined, says the difference in words, and Alt+O puts the text of the
  other reader in the field. Every line is still decided on the scan by a person.
- Correct: new button **Only some words corrected** (Alt + W), for a line where you can correct one or a
  few words but cannot read the rest with certainty. The correction is shown in View and Search and in
  the name finder, the line is counted apart ("partly corrected") and it never becomes a training line.
- Search: new mode **Names in old spellings**. Every word is also searched in the old spellings the name
  finder makes (Pieter, Pyter, Pytter; Hayes, Hayesen, Hayesdr; c or k, z or s, v or f), and one or two
  letters may differ. The words that made the hit are marked.
- Search: when the collection has an **index of names made by people**, the deeds that name the person
  are listed above the text hits, with date, folio, the people of the deed and a button to the scan.
  Those names were read by people, so a person is found where Loghi read the name wrong.
- The lines checked by people can be kept in git as a copy (`settings/corrections/`): the server on the own
  computer then commits and pushes that folder, ten minutes after the last check. Since the entry above
  this is something you switch on.
- View: the text beside the scan can be made wider or narrower: drag the bar between scan and text, use
  the buttons Text wider and Text narrower, or the arrow keys on the bar. The width is remembered.
- View: **select a piece** of the scan. Drag a box over the scan (button Select a piece, the key S, or
  drag with Shift held) and the text pane shows only the lines in the box; the scan zooms to the piece.
  With the keyboard: Shift + up or down from the chosen line. Copy the piece; Esc shows all lines again.
- New tab **Correct**: check a line against the scan. The line is cut from the scan and shown very large
  above the field with the text; Enter saves and goes to the next line that nobody checked yet (in reading
  order, or unsure lines first). A line can be right as read, corrected or unreadable; a check can be
  withdrawn. Loghi's own files are never changed: checks are kept in `settings/corrections/`. View, Search
  and the name finder show the checked text with a tag in words. Works with the keyboard alone and with a
  screen reader; three languages; Lighthouse accessibility 100.
- **Training set** from the checked lines, in the format Loghi trains on: ground truth, line images cut by
  Loghi's own tool, and list files with path, tab, text. Collections with scans for own use only
  (FamilySearch) are marked, and so is their training set.
- A table shows per book how many lines were checked and how many letters Loghi read wrong in them.
- With an index of names made by people (AlleFriezen) the Correct tab shows the names of the deed on the
  scan as a help, and can go straight to the lines with a name that was nearly read right.
- Server mode: new role `corrector` (may check lines, nothing else).
- Fixed: the Log out button was visible on the own computer; the header no longer sticks out of a narrow
  screen with large text.
- Name finder: hits with a **possible reading error**. One word of the name is there as usual and the other
  only fits when Loghi made its typical reading errors in it (u for n, y for i, S for P). Which letter
  changes are typical is learned from the AlleFriezen index (`reading_errors.json`, made by
  `tools_reading_errors.py`). These hits are kept apart: two new choices under Which hits show them, with
  or without a relative on the same scan; they never count as strong, as a tag in View or as support for
  somebody else. Measured on a book the learning did not see: people of the index found on their scan
  62 % -> 70 %; the separate list holds about half as much noise as the usual hits.
- New look: one calm dark blue theme, thinner lines, softer
  contrast (still far above the accessibility minimum). The light theme and the theme chooser are gone.
- Progress: one block per book, as in the old viewer. Each state has its own shape (filled, half, round,
  empty) and a count in words; arrow keys move between blocks, Enter opens the book.
- Reading queue: a book can be read again from copies of the scans that are twice as large. On large
  pages with small writing the line finder then finds about 100 lines per scan instead of 10 to 30. The
  scans themselves are not changed; the old PageXML is kept as .xml.bak. (For now only through the API:
  POST /api/queue with "enlarge": 2.)
- Home page as the first tab: slogan, a search box, a short text about Loghi-studio, numbers and the
  collections. The page now presents itself as a reader of old Frisian documents, with a small pompeblêd.
- Three languages: Dutch (default), Frisian and English, chosen at the top right. All fixed texts are
  translated, and the changing texts of Home, View, Search, Progress and the hits of the Name finder.
  Still English: changing texts of Add, Queue, Collections and the lists of names, and messages that come
  from the server. Translations are in lang/translations.json; tools_i18n_build.py writes them into the page.
- High contrast switch for low vision (black, white, yellow, thicker lines); follows the system setting
  until it is chosen by hand. Lighthouse accessibility audit: 100 on Home, View and Queue.

## 0.5.0-beta (20 Nov 2026)
- Name finder: several lists of names. Each list can be switched on and off, renamed and removed.
- Import many names at once, from a file or pasted text. Loghi-studio makes the search forms itself
  (first name with patronymic, first name with surname, old spellings) and keeps the reference to the
  family tree, so a hit links back to the page of that person. `tools_gedcom_names.py` makes an import
  file with relatives from a GEDCOM file.
- Hits are shown per person, collapsed, with numbers; filters on list, strength, book and name; 50 people
  per page. All hits can be downloaded as a CSV file.
- A hit is marked "with a relative" when a partner, parent or child is named on the same scan. For a
  very common name (more than 100 strong hits) only those hits are shown by default.
- A name that Loghi read as two words ("Sij brensz"), also across the end of a line, is found now.
- Much faster: about 90 seconds for 718 names in 27,500 scans (the old code needed 80 seconds for 89
  names). After a change only the changed names are searched again.
- The limit of 5,000 hits per book, which dropped hits without telling, is gone. The limit is now 300
  hits per name per book, and the page tells when it was reached.

## 0.4.0-beta (20 Nov 2026)
- New tab Queue: books are read by Loghi from the page, one at a time. Change the order, pause and resume,
  reading model per book, number of threads (by day and at night), expected finishing time.
- A book is read in chunks of 20 scans, so after a stop or a restart only the running chunk is read again.
- A scan that fails is tried once more and then skipped; skipped scans can be tried again on request.
  Scans whose read failed in an earlier run (lines found, but never read) are found automatically.
- The queue waits while Docker is not running or while another Loghi run is active, and continues by itself.
- Add: a new book can go straight into the reading queue.
- The whole application is in English now (interface, messages, file names in `settings/`).
  Existing Dutch settings files are converted automatically on the first start.

## 0.3.0-beta (20 Nov 2026)
- New tab Add: add a book from a folder with scans (a copy; the source is left untouched)
  or download it from Tresoar with finding aid and inventory number.
- Jobs run in the background, one at a time, with progress and a Stop button; an interrupted job continues
  after a restart. 25 GB of disk space always stays free.
- The downloader detects whether a finding aid uses scan numbers of 6, 5 or 4 digits.
- Shortcut on the desktop and an explanation about a bookmark in the footer.

## 0.2.0-beta (20 Nov 2026)
- The name finder is now part of Loghi-studio: manage the list of names in the page (name, other spellings,
  search mode fuzzy or exact, per collection or everywhere).
- Searches in the background: at start, after every change of the list and every 10 minutes for newly read books.
- Every hit is strong or weak, based on the spelling and on how sure Loghi is of the line.
- Short names (4 letters or fewer) must match exactly; "welke" is no longer found as Eelck.
- The hits of the old search scripts can still be seen through Source: Old search scripts.

## 0.1.0-beta (20 Nov 2026)
- First version: View, Search, Name finder, Progress, Collections.
- Collections in a settings file instead of in the code.
- Accessible page: large text, high contrast, keyboard, labels for the screen reader.
- Unsure lines marked with [?] and [??].
