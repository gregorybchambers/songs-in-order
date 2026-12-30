# Fine-tune your plan

Optional changes to make before you run `apply`. Most end with running `plan` again, which never changes Spotify but does replace `removals.csv` and `additions.csv`, so review those files last. Put all the options you use in the same `plan` command: each run starts over, and `apply` doesn't take them. [Every option](#every-option) shows which command each one goes with. Back to the [README](../README.md).

## Which songs get a new date

It depends on whether your export has like dates. `plan` shows which case you are in on its `Mode` line.

| Songs in your Liked Songs | Export with dates (`dated`) | Export without dates (`order-only`) |
|---|---|---|
| Also in your export | New date, unless you liked them on Spotify before the oldest like in the export | New date, **even if you liked them on Spotify years ago** |
| Only on Spotify, newer than the oldest like in the export | New date, placed among the others by when you liked them | Keep their date |
| Only on Spotify, older than that | Keep their date | Keep their date |

To protect older likes in either case, [leave them alone](#leave-older-likes-alone).

## Leave older likes alone

1. Run this with your own date:

   ```sh
   songs-in-order plan --source my_export.json --keep-before 2020-01-01
   ```

**You should see:** a `Mode` line ending `likes before 2020-01-01 are never touched`. If your export's oldest like is later than your date, the line shows that later date instead.

## Remove copies from one transfer only

Use this if you ran an earlier transfer or rebuild, or if `plan` found no transfer or the wrong date.

1. Run this with the day of the transfer. Dates are in UTC, so if it ran close to midnight, use the day before:

   ```sh
   songs-in-order plan --source my_export.json --since 2026-11-20
   ```

**You should see:** `transfer taken to start 2026-11-20`, and only songs added since then in `removals.csv`.

An earlier date makes more songs eligible for removal, so read `removals.csv` again. `--since` limits removals only. To protect older likes from new dates as well, add [`--keep-before`](#leave-older-likes-alone).

## Match a song by hand

Try [`--add-missing`](your-library.md#3-plan-and-review-what-goes) first, which looks for the song on Spotify. It accepts only the same recording, or the same title, artist and mix with a length at most 25 seconds off. For a song with only a near match, [it asks you](your-library.md#3-plan-and-review-what-goes).

**To change an answer**, delete the song's row from `overrides.csv` (yes) or `declined.csv` (no) in `songs-in-order-run/`, and run `plan` again. It asks about that song again.

The same suggestions are in `unmatched.csv`, with the reason in `status`:

**Rows marked `ONLY_OTHER_VERSION_ON_SPOTIFY` or `ONLY_OTHER_VERSION_LIKED`** have the closest song already filled in: `on_spotify` names it, and `length` and `spotify_length` show how far apart they are. A music video is often longer than the song. With `ONLY_OTHER_VERSION_LIKED`, it is already in your Liked Songs, and taking it moves it to this song's place. To take these suggestions without the questions, save a copy of `unmatched.csv` as `overrides.csv` in the same folder, delete the row of any song you don't want, and run `plan` again. If you already have an `overrides.csv`, add the rows to it instead.

**Rows marked `SAME_REMIX_CHECK_ARTIST`** have the same title and the same named remix, but your export has no artist, or a channel name, to compare with. Check the artist in `on_spotify`, then take the suggestion the same way.

**Rows marked `SIMILAR_TITLE_CHECK_IT`** name the most similar title on Spotify by the same artist, in case one of the two has a typo. `similarity` says how alike their least similar word is. Below 80%, nothing is suggested. It can be a different song, so compare the titles before you take the suggestion.

**Rows with `long: maybe a full set or mix`** run over 15 minutes. Spotify may have the set as an album or a playlist of separate songs. Compare `length` with the total length Spotify shows there. The tool doesn't look for playlists.

For any other song, or one that was matched to the wrong version (`plan.csv` shows its `source_row`):

1. Open `songs-in-order-run/unmatched.csv` and note the song's `source_row`. `liked_at` is when you liked it, in UTC. Use that number, not your spreadsheet's row number. When you combine exports, it counts through the combined list.
2. In Spotify, copy the song's link. The id is the part after `/track/`, before any `?`. The song doesn't have to be liked yet.
3. Create `songs-in-order-run/overrides.csv`:

   ```
   source_row,spotify_id
   12,THE_ID_YOU_COPIED
   ```

4. Run `plan` again.

**You should see:** one fewer song in `Source songs without a match`.

To protect a second version from removal as well, add a `keep_also` column and put `yes` on that version's row.

## Find artists under another name

Use this if songs are in `unmatched.csv` because Spotify lists the artist under another name, such as an older name or one in another alphabet. For each song `--add-missing` can't find, it asks [MusicBrainz](https://musicbrainz.org), a free music database, for the artist's other names, and searches Spotify again.

**What is sent to MusicBrainz:** the artist's name and link from your export, and the contact below. No song titles, and nothing from Spotify.

1. Run `plan` with both options:

   ```sh
   songs-in-order plan --source my_export.json --add-missing --musicbrainz
   ```

   Every song that wasn't found before is searched again, so this takes longer and uses more of Spotify's daily limit.

2. The first time, it asks for your email address or a web page, because MusicBrainz wants a way to reach whoever is calling. The answer is saved in `.env` as `MUSICBRAINZ_CONTACT`. Change it there if you need to.

**You should see:** the songs it found in `additions.csv`. Compare the artist with the one under `in_export` before you run `apply`.

**`MusicBrainz is too busy`:** this happens at times. Run the same command again, and it carries on.

If several artists share a name and your export has no link that MusicBrainz knows, it doesn't guess.

## Get real like dates from TIDAL

Soundiiz's TIDAL exports have no dates. This reads them with the community [tidalapi](https://github.com/tamland/python-tidal) library, which is unofficial and may break when TIDAL changes.

1. Run `pip install -e ".[tidal]"`
2. Run `songs-in-order dates --source my_export.json` and approve the login link it shows.
3. Run `plan` again.

**You should see:** `Using like dates from songs-in-order-run/dates.csv (date adapter).`

If you export from TIDAL again, repeat step 2: the dates are tied to the file's rows, and old ones would land on the wrong songs. If you use `--workdir`, give the same folder to `dates` and `plan`. There is no demo of `dates`.

## Combine several exports

Use this if your likes are spread over more than one service. The songs are put in one order by like date. A song that is in more than one export is kept once, at the date you first liked it. To use the date you last liked it instead, add `--latest-like` to both commands below.

Every export needs like dates. If one of them is a TIDAL export without dates, [fetch its dates](#get-real-like-dates-from-tidal) first.

1. Check them together, with one `--source` for each file:

   ```sh
   songs-in-order check --source tidal.json --source youtube.json
   ```

2. Run `plan` with the same `--source` options, plus any others you use:

   ```sh
   songs-in-order plan --source tidal.json --source youtube.json --add-missing
   ```

**You should see:** a `Combined` line with the number of songs, the oldest and newest like, and how many were in more than one export.

**Already did a rebuild with this tool?** Its songs now carry the date of that rebuild, so use its `plan.csv` as one of the sources to keep the order it had. Give the new rebuild its own folder:

```sh
songs-in-order plan --source songs-in-order-run/plan.csv --source youtube.json --workdir songs-in-order-combined --since YYYY-MM-DD
```

Replace `YYYY-MM-DD` with today's date, or the day of a transfer you made after that rebuild. Without `--since`, the earlier rebuild is taken for a transfer. Add `--workdir songs-in-order-combined` to `apply` and `verify` too. The Spotify login is kept in the folder, so you will be asked to approve it again. This works only if the export behind the earlier rebuild had dates.

## Use a YouTube Music export

These work, and Soundiiz includes the like dates. They have no ISRC (the recording's id number), so songs are matched by title, artist and length, and `unmatched.csv` may be longer. A liked music video often runs longer than the song, so `--add-missing` accepts up to 25 seconds' difference: check `seconds_off` in `additions.csv`. With a bigger difference, the song is only suggested in `unmatched.csv`. See [Match a song by hand](#match-a-song-by-hand).

## Try your own export without Spotify

1. Run `songs-in-order plan --demo --source my_export.json --workdir songs-in-order-demo-mine`

**You should see:** a plan for your songs against a pretend Spotify library. That library is made from the first export you use in a folder, so give each export a new `--workdir`.

## Every option

| Option | Goes with | What it does |
|---|---|---|
| `--source FILE` | `check`, `plan`, `dates` | your export. Repeat it to [combine several](#combine-several-exports), except with `dates` |
| `--add-missing` | `plan` | [look up songs you haven't liked](your-library.md#3-plan-and-review-what-goes) on Spotify, and add them in order |
| `--musicbrainz` | `plan` | for songs `--add-missing` can't find, [try the artist's other names](#find-artists-under-another-name). Needs `--add-missing`, and doesn't work with `--demo` |
| `--keep-before YYYY-MM-DD` | `plan` | [leave older likes alone](#leave-older-likes-alone) |
| `--since YYYY-MM-DD` | `plan` | the day of the transfer, when `plan` [finds none or the wrong one](#remove-copies-from-one-transfer-only) |
| `--latest-like` | `check`, `plan` | place a song that is in the exports more than once at its latest like, not its first |
| `--csv-tz Europe/Paris` | `check`, `plan` | the time zone of the dates in a CSV export (UTC if you leave it out). JSON exports don't need it |
| `--dry-run` | `apply`, `plan`, `verify`, `auth` | read your real account and change nothing. With `apply`, it shows every change it would make |
| `--leave-late-likes` | `apply` | don't move songs you liked between runs. `verify` then reports songs out of place |
| `--yes` | `apply` | skip the question before changes. Use with care. `verify` still asks before it deletes files |
| `--workdir FOLDER` | all | keep the plan, logs and login in another folder. Use the same one for every command in a rebuild |
| `--demo` | all but `dates` | practice with made-up songs and a pretend Spotify. Not together with `--dry-run` |

If you give `apply` an option that shapes the plan, it stops before changing anything. Other options that don't fit the command are ignored, with a `Note:` that says where they belong.

For scripts: `apply` exits with code 75 when it stops at the daily limit.
