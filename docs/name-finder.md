# The name finder

You make lists of names (name, other spellings, relatives, fuzzy or exact, per collection). Loghi-studio searches for them in
the background, also in books that are read later, and shows the hits per person. All hits can be downloaded as CSV.

## How names are compared
- Spelling is folded first: capitals, accents, ij/y, ck/k, c/k, z/s, sz/s, v/f, ae/aa and doubled letters do not matter.
- In fuzzy mode a word of 5 to 8 letters may differ by one letter and a longer word by two. Words of 4 letters or fewer must
  match.

## What the words with a hit mean
- **Strong**: the spelling matches exactly, or Loghi is sure of the line. Otherwise the hit is **weak**.
- **With a relative**: a relative of that person is named on the same scan.
- **Very common name**: a name with more than 100 strong hits in a collection. If it has relatives, only its hits with a
  relative are shown by default.

At most 300 hits per name per book are kept.

## Importing many names
The file is one of these:

- **Text**, with one name per line, optionally followed by `;` and a reference.
- **JSON**, a list of objects with `name` and optionally `uid`, `given`, `surname`, `sex`, `aka`, `relatives` and `year`.

From a family tree in a GEDCOM file, this makes such a JSON file:

```
python tools_gedcom_names.py tree.ged out.json
```

It leaves out people who may still be alive.

For an imported person the search forms are made automatically: first name and patronymic, first name and surname, and old
spellings (Pieter/Pyter, Sybrant/Sybren, Hayes/Hayesen/Hayesdr, Trijntje/Trijn, Dirk/Durk/Derk). A person with only a first
name is skipped; people with the same name share one entry.

## Reading errors
Some letters are often misread as certain others. `reading_errors.json` lists the typical ones of Loghi, for hits with a
possible reading error. It was learned from an index made by people, with `tools_reading_errors.py`; `--measure` shows what
it brings.
