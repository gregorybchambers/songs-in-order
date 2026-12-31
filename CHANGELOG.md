# Changelog

## 0.2.1 (2026-12-31)

Fixes for crashes and misleading messages. Options and file formats are unchanged, so a rebuild that has
started can be finished with this version.

- `overrides.csv` can replace a match that `plan` already made with a song you haven't liked yet. Before, `plan`
  crashed, or ignored the row when the export had no dates.
- `plan` no longer crashes when the two oldest songs in the export, or more, have no like date.
- `verify` reports a song you unliked as missing, and no longer counts every song below it as out of place.
- `apply` no longer says that songs were removed or moved when Spotify refused, and counts a song that failed in
  several runs once.
- `--csv-tz` should now accept names such as `Europe/Paris` on Windows, which has no list of time zones of its own.
  Not yet tried on Windows.
- `check` and `plan` name a like date they can't read, in place of error text.
- `dates` makes the file with your TIDAL login readable only by you, as SECURITY.md says. A login that fails says so.
- Clearer counts in the summary that `plan` prints.
- `verify` has passed on a second full list, on December 31, 2026: 1,030 songs from TIDAL and YouTube Music
  exports combined, planned and checked with the code of 0.2.0. What that does and doesn't show:
  - 1,028 of the songs came from the first rebuild's `plan.csv`, which names the exact Spotify track. The
    other 2 were near matches, added after a yes to the questions `plan` asks. The wider matching of names
    and symbols added none by itself, so it is still little tested on a real library.
  - `apply` saved only part of the list, so this wasn't a second full run of `apply`.
  - There was nothing to remove, so removals still haven't been run on a real library.
  - The fixes above came later. They have been tested with made-up songs only.

## 0.2.0 (2026-12-30)

First public release. Unofficial and provided as is, without warranty; not affiliated with
Spotify, Soundiiz or any other music service.

New since 0.1.0: likes can go to Spotify without a transfer first, several exports can be combined into
one order, and more songs are found. `plan` asks about near matches, and `verify` offers to delete a
finished rebuild's files.

- `plan --add-missing` asks in the terminal about each song it left out that has a near match on Spotify:
  another length or mix, an unconfirmed artist or a similar title. A yes puts the song in the plan at the
  place where you liked it, and is kept in `overrides.csv`. A no is kept in `declined.csv`. Where no one
  can answer, such as in a script, nothing is asked and the suggestions are in `unmatched.csv` as before.
- `unmatched.csv` also suggests another version that is already in Liked Songs, when the lookup finds no better one.
- `plan` shows what it is doing on one line: Liked Songs read, songs looked up and found, and any wait for
  Spotify or MusicBrainz. Before, it could be silent for many minutes. It also stops trying a MusicBrainz
  that doesn't answer after about a minute per request.
- `--since` and `--keep-before` accept only real dates. Before, a date like `11/20/2026` was compared as
  text with no warning, so `--since` could propose removals from before the transfer.
- `plan` stops once a rebuild has started in that folder, and before it would replace a finished rebuild's
  `plan.csv`. Before, a new plan partway through dropped what was left of the old one.
- `apply` stops if it gets an option that belongs with `plan`. Other misplaced options are named and ignored,
  and `--help` says which command each one goes with.
- `plan` warns when an export without dates would give older Spotify likes a new date, with the
  `--keep-before` to use. `check` says what to run next, and points out CSV dates without a time zone.
- `--musicbrainz` tries again after any temporary error from MusicBrainz, not only when it is busy.
- `apply --dry-run` no longer ends with `Done` as if songs had been saved. `verify` says when `apply` isn't
  finished. Ctrl+C, a lost connection, a damaged export and a review file saved with semicolons get an
  explanation in place of error text.
- First full rebuild of a real library, on December 29-30, 2026: two exports combined with
  `--add-missing`, 1,018 re-saves and 10 new likes. It stopped at Spotify's daily limit after 584,
  carried on the next day, and `verify` passed. There were no extra copies, so removals haven't been
  run on a real library, nor has deleting the files after `verify`, which was added later.
  The wider matching of names and symbols, `--musicbrainz` and the questions about near matches also came
  later. `plan` has been run with them on a real library, but no rebuild has been finished with them yet.
- Repeat `--source` to combine several exports into one order by like date. A song in more than
  one export is kept once, at its first like, or its latest with `--latest-like`. Every export
  needs dates; `dates.csv` is used for the one that has none.
- An earlier rebuild's `plan.csv` can be a source, and songs that name a Spotify id are paired
  with exactly that track.
- `plan --add-missing`: no transfer to Spotify is needed first. Songs in the export that aren't in
  Liked Songs are looked up on Spotify (ISRC, then title and artist) and added in their place in
  the order. Review them in `additions.csv`. A plan stopped by the daily limit carries on where it
  stopped.
- `--add-missing` finds more: two artists in one field (`A & B`), `ft.` credits outside brackets,
  title and artist swapped, video-style titles (`Artist - Title` on another channel, `| Official
  Video`), numbers in words or symbols (`Two Percent` is `2%`), and no separator between artist
  and title. A song that differs only in length, by up to 25 seconds, is added, and
  `additions.csv` shows the difference. With a bigger difference or another mix, nothing is added:
  `unmatched.csv` names it (also when only the artist is missing but the title names a specific
  remix, or the row holds just the remix and the song), and its rows can be used as
  `overrides.csv`. Songs an earlier version didn't find are searched again.
- Symbols, abbreviations and numbers equal their words in titles and artist names: `Pt. II` is
  `Part Two`, `Rock 'n' Roll` is `Rock & Roll`, `21st` is `Twenty-First`, `St. Ada` is `Saint Ada`.
  `Song (Pt. 1)` and `Song (Pt. 2)` are no longer taken for the same song.
- Artist names match across more spellings: `Name Official`, `Name TV` and `NameVEVO` channels,
  `A x B`, `A vs. B` and `A + B`, with or without `The`, spaces, hyphens or full stops, and `$` or
  `!` as a letter.
- `plan --add-missing --musicbrainz`, off by default: for songs that aren't found, asks MusicBrainz for the
  artist's other names and searches again. It sends the artist's name and link from the export, and a
  contact address, which it asks for once and saves in `.env`.
- `unmatched.csv` suggests a similar title by the same artist, with a score, for typos and small spelling
  differences. It is never added by itself, and titles with different numbers are never suggested.
- `unmatched.csv` shows when you liked each song and its length, and marks anything over 15
  minutes as a possible full set or mix, to compare with an album or playlist on Spotify.
- Every song in the export is now listed somewhere, and `plan` says if one isn't. `kept.csv` holds
  the songs you had already liked before the cutoff, which keep their date.
- `plan` counts the new songs you chose in `overrides.csv` on their own line.
- Messages that name a file say which folder it is in.
- A song on several rows is placed at the first like of all of them, or the latest with
  `--latest-like`. Before, the most recent row, or the row already paired, set the date.
- `verify` offers to delete a finished rebuild's files once it passes, because Spotify's terms say to
  delete its data when it is no longer needed. It names every file, says what is lost, and asks every
  time, even with `--yes`; without a terminal it keeps them. `plan.csv` stays, for a later combined rebuild.
- `SPOTIFY_REDIRECT_URI` is now read from `.env`. Before, it was ignored there.

## 0.1.0 (2026-12-12)

First version, never published as a release.

- `check`: validate a Soundiiz JSON or CSV export offline (columns, ISRC and date coverage,
  oldest and newest like date).
- `plan`: match each exported song to one Spotify version (same recording, explicit
  preferred), build the oldest-first save order, and list extra copies for review in
  `removals.csv`. Nothing on Spotify changes.
- `apply`: snapshot, remove the reviewed copies, re-save in order one per second.
  Resumable: stops cleanly at Spotify's daily limit (exit code 75) and continues on the
  next run; songs liked between runs are moved back on top.
- `verify`: read Liked Songs back and report order, untouched dates, removals and repeats.
- `--demo` (fictional data, fake Spotify, no network) and `--dry-run` (your account,
  read-only; it writes no run log or state, so a later real `apply` starts clean).
- `--keep-before YYYY-MM-DD`: likes added before that date are never re-saved or removed,
  which gives undated (order-only) exports a cutoff too.
- Sources: TIDAL and YouTube Music exports from Soundiiz. YouTube Music rows have no ISRC,
  so matching ignores channel suffixes (`Name - Topic`, `NameVEVO`) and a leading
  `Artist - ` in video-style titles.
- Optional TIDAL date adapter (`dates`, needs `tidalapi`).

Known limits:

- Spotify does not let apps set like dates: re-saved songs show the run date.
- The daily limit is unpublished; about 700 saves a day was observed.
- Writes use `PUT`/`DELETE /me/library` (Spotify's February 2026 API). Reads were
  checked against a real library with `--dry-run`; a full real `apply` had not
  been run with this version (see 0.2.0 for the first one).
