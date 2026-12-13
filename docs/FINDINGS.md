# What we measured on our own books

These are notes of one project, not a study. The books are court, orphan and mortgage books of Frisian
lower courts (Het Bildt and others, mostly 17th century), scans of about 2,000 dots wide from Tresoar. All
runs used Loghi 2.3.2. Read the reservations at the end before you lean on a number.

## The yardstick
The index of AlleFriezen (fetched through Open Archives) names the people in every deed of three mortgage
books of Het Bildt (1606 to 1639) and the scan on which the deed starts. Those names were read by people.
For every word of those names (4 letters or more) we count whether the text Loghi read on that scan and
the next one holds it: right (the same after folding the spelling), nearly (one or two letters off) or
missing. `tools_index_recall.py` does the counting.

The measure has a ceiling below 100 %: the index sometimes spells a name in a modern way, and a deed can
run on past the second scan.

## 1. Enlarging the scan before the line finder
On scans of a large folio with small writing, the line finder (Laypa, model baseline2) missed most lines:
one double page had 11 lines in the PageXML where the scan has about 100. In the three mortgage books
31 to 60 % of the scans had fewer than 25 lines; ordinary books have a median of 66 to 76 lines a scan.

Enlarging the scan twice (Lanczos) before the line finder and the cutting of the lines, and scaling the
positions back afterwards, repaired this:
- Four scans, 38 name words of the index: 4 right with the old lines; 24 right, 9 nearly and 6 missing
  after enlarging (91 to 106 lines a scan). A sharper copy of 4,000 dots from the archive gave the same
  (25 right), so enlarging the scan one already has is enough.
- A whole book of 239 scans read again enlarged: 18,068 lines against 15,357, and 545,163 letters against
  354,643, that is 54 % more text.

The reading queue of Loghi-studio can read a book enlarged.
Section 6 says why this works and where it stops working.

## 2. Which reading model
Forty indexed scans (41 deeds, 401 name words), all read enlarged twice on the same lines:

| model | right | nearly | missing |
|---|---|---|---|
| generic_new_17 (2023-05-25) | 59 % | 19 % | 21 % |
| GLOBALISE (2023-08) | 66 % | 17 % | 17 % |

On one whole book (597 deeds) the difference was smaller: 59 % right for generic_new_17 and 61 % for
GLOBALISE, both enlarged. GLOBALISE read at the size of the scan gave 58 %: its gain only shows on the
enlarged line images.

## 3. Transkribus as a comparison
The 25 scans of that book on which our best reading found the fewest names (25 deeds, 296 name words) were
read with the free Dutch model of Transkribus, The Dutchess I, at the size of the scan:

| reading | right | nearly | missing |
|---|---|---|---|
| generic_new_17, enlarged | 33 % | 25 % | 42 % |
| GLOBALISE, enlarged | 34 % | 25 % | 41 % |
| Transkribus, The Dutchess I | 30 % | 22 % | 48 % |

The scans were chosen where GLOBALISE did badly, which works against GLOBALISE. The paid models of
Transkribus were not tried, and Transkribus did not get the enlarged scan.

## 4. Fine-tuning on public ground truth
- GLOBALISE ground truth (doi:10.34894/IQ0YMT; 2,938 lines, 3 epochs): 8.10 % of the letters wrong before
  and 8.11 % after on its validation lines. As expected: that set was used to make the model.
- Kronieken corpus (Chronicling Novelty, Leiden; text typed by volunteers; the site
  kronieken.transkribus.eu gives PageXML with baselines per page). Seven chronicles of 1600 to 1650,
  36,712 training lines with the GLOBALISE lines mixed in, 2 epochs on top of GLOBALISE: 8.58 % of the
  letters wrong before and 8.02 % after on 1,712 lines of chronicle pages that were not trained on. On
  the forty indexed scans of our own books: 63 % of the name words right, against 66 % for GLOBALISE
  itself. So the model learned the chronicles a little better and our books not at all.

Our conclusion so far: public sets do not lift the reading of these books; what is left is lines of the
books themselves, checked by people. The Correct tab is made for that. It has not yet been shown that
this works.

## 5. Time and money on a rented graphics card
Line finding, cutting, reading and merging for 239 scans (enlarged twice, 18,238 lines) took 16 minutes
of work on rented cards (line finding 0.57 seconds a scan on an RTX 4000 Ada; reading 30 lines a second on
an RTX 2000 Ada, 100 a second on an RTX 3090), about 0.2 dollar. Fine-tuning on 36,712 lines took 41
minutes an epoch on an A40. The scripts are in `runpod_jobs/` and `tools_runpod_*`.

## 6. Why enlarging helps, and where it hurts
Added 1 December 2026, after reading the source of Laypa, loghi-htr and loghi-tooling at 2.3.2.

Why it helps. Laypa halves every scan before it looks for lines (`INPUT.SCALING_TEST 0.5` in the config of
baseline2; the model was trained that way on scans of 300 dpi). loghi-tooling has fixed minimums in pixels
(`DEFAULT_MINIMUM_INTERLINE_DISTANCE = 35`, `MINIMUM_XHEIGHT = 15`). Our scans of 1,600 to 3,000 dots wide
have 30 to 60 dots between two lines, at or under those minimums. Enlarged twice they fit what both
programs expect. A setting that follows the size of the writing, in place of fixed pixels, would do the
same without the detour.

Where it hurts. Scans from another source of about 5,700 dots wide, with about 90 dots between lines,
were first read enlarged twice as well. Six of those scans read both ways with the same reading model:

| read | lines | snippets | letters | mean confidence | line finder, seconds a scan |
|---|---|---|---|---|---|
| at the size of the scan | 401 | 43 | 11,374 | 0.823 | 10.6 |
| enlarged twice | 504 | 130 | 11,232 | 0.819 | 46 |

A snippet is a line shorter than 3 % of the width of the page. So on large scans enlarging cuts lines into
pieces, adds no text and makes the line finder four times as slow. We saw no such loss on scans of 2,600
and 3,000 dots. The reading queue now reads scans of 4,000 dots or more on the longest side as they are
(`"enlarge": "auto"`), and smaller ones enlarged twice.

Enlarging three times instead of twice, on 20 of the forty indexed scans: 1,698 lines against 1,648, and
115 name words right against 120 of 202. No gain.

## 7. The reading depends on which lines are read together
The reading model (GLOBALISE 2023-08, loghi-htr 2.3.2) has no masking layer. loghi-htr reads the lines in
groups of 32 and fills every line image up to the widest of its group (`padded_batch`, value -10). The
model sees that filling, so what it reads in a line depends on the other lines of its group.

The same 3,513 line images of the forty indexed scans, read in another grouping: 48 % of the lines got
another text and 2.1 % of the letters differed. Name words of the index (401), and the seconds the
reading step took on 14 processor threads:

| grouping | right | nearly | missing | seconds |
|---|---|---|---|---|
| order of the folder (as Loghi does now) | 264 | 68 | 69 | 1,282 (partly on fewer threads) |
| shuffled | 268 | 59 | 74 | 1,007 |
| sorted by width | 259 | 71 | 71 | 800 |
| sorted by width, at least 256 dots of filling | 256 | 73 | 72 | 941 |
| every group filled up to the widest line of all | 262 | 70 | 69 | 1,670 |

Taking, per line, the more confident reading of two runs gave 263 right.

What we take from it:
- Sorting the lines by width makes the reading step 1.3 to 1.6 times as fast on a processor, but did not
  read better here (the two sorted runs are the lowest). We left the order as it is.
- The spread of 256 to 268 comes from the grouping alone. A difference of one or two points between two
  models on this sample (section 2) is within that noise.
- A model trained with masking, or with the same filling as at reading time, should not have this. We did
  not try that.

## 8. Processor threads
On a processor the line finder took about 2 seconds for every million dots it gets, and used 8 threads
whatever was given (16 available; `OMP_NUM_THREADS` 14 or 16 made no difference: 10.6 seconds a scan each
time). Threads above 8 only helped the reading step. Share of the time, scans enlarged twice, 14 threads:
scans of 2,000 dots wide 29 % line finding and 64 % reading; 3,000 dots 42 % and 50 %; 5,700 dots 65 %
and 27 %.

## Reservations
- The samples are small. On 401 name words a difference of 3 points is 12 words.
- One collection, one region, mostly hands of 1606 to 1639.
- The measure counts names, not all letters, and has a ceiling that we did not measure.
- Nobody else has repeated these measurements yet.
- Sections 6 to 8 rest on six, twenty and forty scans, and each run was done once.
