# songs-in-order

> **Unofficial. Use at your own risk.**
> This project is not affiliated with, endorsed by, or supported by Spotify, Soundiiz, TIDAL, YouTube Music
> or any other music service.
> It is provided "as is", without warranty of any kind, under the GNU AGPL-3.0-or-later; see [LICENSE](LICENSE).

## Why this exists

So you're moving to Spotify. A transfer service like Soundiiz does the heavy lifting:
it reads years of likes from your old service and finds each song on Spotify. Then you
open Liked Songs and something is off.

The same song shows up two or three times. One copy is explicit, another is clean, a
third is a different release of the same track. Here and there a remix or radio edit
has stood in for the version you actually liked. And the order is gone: years of likes
now sit in a few big blocks, stamped with the days you ran the transfer.

None of that is really the transfer's fault. Spotify's catalog often holds several
releases of one recording, a matcher has to pick one, and if you run a transfer more
than once (we did) each run adds its own copies.

In our case, 778 liked songs on TIDAL had turned into 1,681 Liked Songs on Spotify,
including years of likes that started on Spotify itself. Sorting it out meant removing
136 extra copies of the same mix, 5 wrong mixes and 1 clean copy that should have been
explicit.

songs-in-order is the part that's left. It matches each song in your export to the one
Spotify version that fits (same recording, explicit when there is one), removes the
extra copies once you've reviewed the list, and rebuilds Liked Songs in the order you
liked them. Older Spotify likes stay untouched underneath.

## What this does to your library

- It re-saves songs in your Spotify Liked Songs, oldest like first, one per second.
- Likes older than the first like in your export are not touched.
- It removes extra copies only from a list you review and confirm, and it saves a
  snapshot of Liked Songs first.
- It runs only on your computer, with your own Spotify developer app.
  No data or tokens leave your machine.

## A heads-up about dates

The bad news first: your original like dates won't come along. Spotify lets apps add a
song to Liked Songs but not say when you liked it, so every song this tool re-saves is
stamped with the day you run it. The good news: the order is yours. Songs are saved
oldest first, a second apart, so Liked Songs sorted by "Date added" plays back in the
order you actually liked them. Older Spotify likes that predate your export keep their
real dates and stay underneath.

## Try it first (no account, no files leave your machine)

```sh
pip install -e .
songs-in-order check --demo     # a fictional export
songs-in-order plan --demo      # what would change, against a fake Spotify library
songs-in-order apply --demo     # stops at a small fake daily limit...
songs-in-order apply --demo     # ...and resumes, moving a "late like" back on top
songs-in-order verify --demo
```

See your own export go through the same demo, still offline:

```sh
songs-in-order check --source my_export.csv
songs-in-order plan --demo --source my_export.csv --workdir songs-in-order-demo-mine
```

(`python -m songs_in_order ...` works too, without installing.)

## Using it for real

You need Python 3.10+, Spotify Premium, a terminal, and about 15 minutes of setup.

1. **Export your likes.** Use Soundiiz to export your old service's liked/favorite tracks
   as JSON or CSV ([Soundiiz guide](https://soundiiz.com/tutorial/export-soundiiz-to-json)).
   Keep the file's order: newest like first. Run `songs-in-order check --source FILE`.
   YouTube Music exports work too (Soundiiz's include like dates). They carry no ISRC, so songs are paired by title,
   artist and length ("Name - Topic" channel names are handled), and `unmatched.csv` may be
   longer than with other services.
2. **Create your own Spotify app** at Spotify for Developers
   ([getting started](https://developer.spotify.com/documentation/web-api/tutorials/getting-started)).
   Add yourself as its user. Set the redirect URI to exactly `http://127.0.0.1:8888/callback`
   (Spotify does not allow `localhost`; see [redirect URIs](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri)).
   Copy `.env.example` to `.env` and paste the app's client id. No client secret is needed.
3. **Log in:** `songs-in-order auth`. Your browser opens; approve. The login is cached in
   `songs-in-order-run/` and lasts about six months.
4. **Optional, TIDAL only: real like dates.** Soundiiz's TIDAL exports have no dates, so
   order comes from the file alone and your Spotify-only likes can't be woven in by date.
   `pip install -e ".[tidal]"` then `songs-in-order dates --source FILE` reads your dates
   from TIDAL with the community [tidalapi](https://github.com/tamland/python-tidal) library
   (unofficial; it may break when TIDAL changes).
5. **Plan:** `songs-in-order plan --source FILE`. Nothing changes on Spotify. It writes
   `plan.csv`, `removals.csv` and `unmatched.csv` to `songs-in-order-run/`.
   - Read `removals.csv`. Delete any row to keep that song.
   - `unmatched.csv` lists songs with no Spotify match. To fix one, create
     `overrides.csv` with `source_row,spotify_id` (the id from the song's Spotify link).
   - Liked songs on Spotify long before your export that you want left exactly as they are?
     Add `--keep-before YYYY-MM-DD`: likes added before that date are never re-saved or
     removed. This matters most when your export has no dates.
   - Already ran a rebuild or a transfer earlier? Pass `--since YYYY-MM-DD` (the day of this
     transfer) so only copies added by it are proposed for removal.
   - Want to see the writes without making them? `songs-in-order apply --dry-run` uses
     read-only access and prints each would-be change.
6. **Apply:** `songs-in-order apply`. It asks you to type `yes`, takes a snapshot, removes
   the reviewed copies, then re-saves in order.
7. **Verify:** `songs-in-order verify` reads Liked Songs back and writes `verify_report.md`.

## Daily limit and resuming

Spotify caps how many calls a personal developer app can make per day. The cap is not
published; on our test run it stopped after about 727 saves. Larger libraries take more
than one day, and that's expected.

- `plan` tells you how many saves are needed and roughly how many days that is.
- When Spotify says the daily limit is reached, `apply` stops on its own, prints the
  local time it can continue, and exits (code 75). Nothing is lost.
- Run `apply` again after that time. It reads its log, skips everything already done,
  and carries on from the next song. Running it early is harmless: it stops again.
- Liked something new between runs? No problem: `apply` spots it, finishes the rebuild,
  then moves your new likes back above the rebuilt history, in order
  (`--leave-late-likes` turns this off).
- Other apps on your developer account share the same limit, so pause them too.
- Run `verify` after the last `apply`; it reads your whole library, which also counts.

## Undo

`songs-in-order-run/snapshot.json` lists every like as it was before the first `apply`,
and `run_log.csv` records every change. Removed songs can be liked again from their
ids. Original like dates can't be restored by any app, which is why the tool asks first.

## Credits

Built and tested moving a TIDAL library to Spotify, with Soundiiz handling the export and
playlist transfer. Any service's export with an order or like dates can be the source.

## Spotify end-user terms

By using this tool with Spotify you agree that:

- Spotify makes no warranties or representations about this tool and disclaims all
  liability for it.
- You will not modify, reverse engineer or create derivative works of the Spotify
  Platform, Service or Content.
- You, not Spotify, are responsible for your use of this tool.
- Spotify is a third-party beneficiary of these terms and may enforce them.

## Support

None. Issues may be read; nothing is promised. Spotify's and TIDAL's APIs can change or be
withdrawn at any time, and this tool may stop working without notice. See
[CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## License

Copyright (C) 2026 Gregory B. Chambers. This program is free software: you can redistribute
it and/or modify it under the terms of the GNU Affero General Public License as published
by the Free Software Foundation, either version 3 of the License, or (at your option) any
later version. It is distributed WITHOUT ANY WARRANTY; see [LICENSE](LICENSE).
