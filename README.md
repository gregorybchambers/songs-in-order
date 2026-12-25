# songs-in-order

> **Unofficial. Use at your own risk.**
> This project is not affiliated with, endorsed by, or supported by Spotify, Soundiiz or any other music service.
> It is provided "as is", without warranty of any kind, under the GNU AGPL-3.0-or-later; see [LICENSE](LICENSE).

Puts your Spotify Liked Songs back in the order you liked them, after you move from another music service.

It works from an export of your old likes, or [several exports combined](docs/fine-tune.md#combine-several-exports), and starts from wherever you are:

- **You haven't moved your likes yet.** It finds each song on Spotify and likes it, oldest first.
- **You already used a transfer service like Soundiiz, and something is off.** Songs show up two or three times, a remix has replaced the version you liked, and the order is gone. It picks the best version of each song, removes the extra copies you approve, adds the songs the transfer missed if you ask, and saves everything again in the right order.

**It can't bring back your original like dates.** Spotify stamps every re-saved song with the day you run this. You get the order back, not the dates.

**It's new.** Version 0.1.0 has been tested with the demo and in read-only mode on a real library. A full rebuild, and finding missing songs on the real Spotify, have not yet been run with it.

## Before you start

**To try the demo:** git, Python 3.10 or later (`python3 --version`) and a terminal. No account needed.

**To use it on your own library**, also:

- an export of your likes from your old service, as JSON or CSV. Soundiiz can make one on a paid plan
- Spotify Premium, and about 15 minutes to set up access
- patience: Spotify limits how much an app can change. It stopped our test run after about 727 songs, so a big library takes more than one day

**What it touches:** your Liked Songs, never your playlists. It saves the songs in your export, adds new ones only if you ask, and removes only what's left on a list you review. Some other likes can get a new date too: see [which songs get a new date](docs/fine-tune.md#which-songs-get-a-new-date). It runs on your computer and talks only to Spotify (and TIDAL, if you ask it to).

## Quick start: try the demo

This uses made-up songs and a pretend Spotify, so nothing real can change.

1. Get the code:

   ```sh
   git clone https://github.com/gregorybchambers/songs-in-order.git
   cd songs-in-order
   ```

2. Install it in its own space (on Windows, the second line is `.venv\Scripts\activate`):

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e .
   ```

3. See what would change:

   ```sh
   songs-in-order plan --demo
   ```

4. Make the changes. Type `yes` when it asks. It stops partway on purpose, to show you the daily limit:

   ```sh
   songs-in-order apply --demo
   ```

5. Finish, then check the result:

   ```sh
   songs-in-order apply --demo
   songs-in-order verify --demo
   ```

**You should see**, among other lines:

```
## Order of the rebuilt songs: OK
## Untouched likes keep their dates: 4/4
## Removed copies gone: 7/7
## Repeated songs: none
**Result: PASS**
```

To see it find the songs a transfer missed, run `songs-in-order plan --demo --add-missing` in place of step 3.

## Step by step: your own library

[Rebuild your own library](docs/your-library.md) takes you through each task:

1. [Check your export](docs/your-library.md#1-check-your-export)
2. [Connect Spotify](docs/your-library.md#2-connect-spotify)
3. [Plan, and review what goes](docs/your-library.md#3-plan-and-review-what-goes)
4. [Rebuild your Liked Songs](docs/your-library.md#4-rebuild-your-liked-songs)
5. [Check the result](docs/your-library.md#5-check-the-result)

Nothing on Spotify changes until step 4, and it asks you first.

## What you see and can do

| Command | What it does | Changes Spotify? |
|---|---|---|
| `check` | reads your export and reports what is in it | No |
| `auth` | logs you in to Spotify | No |
| `dates` | gets like dates from TIDAL | No |
| `plan` | works out what to re-save and remove | No |
| `apply` | makes the changes, and carries on where it stopped | **Yes** |
| `verify` | compares Liked Songs with the plan | No |

Add `--demo` to `check`, `plan`, `apply` or `verify` to practice. More options are in [Fine-tune your plan](docs/fine-tune.md).

Your files are in `songs-in-order-run/` (the demo's are in `songs-in-order-demo/`):

| File | What it's for |
|---|---|
| `plan.csv` | every planned change, in order. Editing it does nothing |
| `additions.csv` | new songs that `--add-missing` will add. You edit this one |
| `removals.csv` | songs to remove. You edit this one |
| `unmatched.csv` | songs in your export that won't be saved, because no match was found |
| `snapshot.json` | your likes before the first change. Keep it |
| `run_log.csv` | everything done so far. It needs this to resume |
| `lookups.jsonl` | what `--add-missing` found so far. It needs this to resume |
| `verify_report.md` | the last check |

## When something goes wrong

- **`Spotify's daily limit is reached`**: nothing is lost. Run the same command again after the time shown. Other apps on your Spotify developer account share the limit, so pause them.
- **`Set SPOTIFY_CLIENT_ID in .env`**: [connect Spotify](docs/your-library.md#2-connect-spotify), and run commands from the folder that holds `.env`.
- **`No plan in songs-in-order-run/. Run plan first.`**: run `plan`, from the same folder as before.
- **`no transfer burst found`**: it could not tell when your transfer happened, so it proposes no removals. [Give it the date](docs/fine-tune.md#remove-copies-from-one-transfer-only).
- **`actions failed`**: run `apply` again to retry them.
- **You need to stop partway:** press Ctrl+C. The error text that appears is harmless. Run `apply` to carry on.
- **You liked new songs between runs:** `apply` moves them back to the top at the end.
- **You want a removed song back:** see [Undo a removal](docs/your-library.md#undo-a-removal).

## Get help

Support: none. Issues may be read; nothing is promised. Spotify's and TIDAL's APIs can change or be
withdrawn at any time, and this tool may stop working without notice. Never post your export, your
`.env` or anything from `songs-in-order-run/`, which holds your listening history and your login. See
[CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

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

## License

Copyright (C) 2026 Gregory B. Chambers. This program is free software: you can redistribute
it and/or modify it under the terms of the GNU Affero General Public License as published
by the Free Software Foundation, either version 3 of the License, or (at your option) any
later version. It is distributed WITHOUT ANY WARRANTY; see [LICENSE](LICENSE).
