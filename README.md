# songs-in-order

> **Unofficial. Use at your own risk.**
> This project is not affiliated with, endorsed by, or supported by Spotify, Soundiiz or any other music service.
> It is provided "as is", without warranty of any kind, under the GNU AGPL-3.0-or-later; see [LICENSE](LICENSE).

Puts your Spotify Liked Songs back in the order you liked them, after you move from another music service.

It works from an export: a file listing your old likes. You can make one with [Soundiiz](https://soundiiz.com), a website that moves music between services. It has been tested with TIDAL and YouTube/YouTube Music, via Soundiiz. For other services, the `check` command tells you whether it can read the file.

It starts from wherever you are:

- **You haven't moved your likes yet.** It finds each song on Spotify and likes it, oldest first.
- **You already used a transfer service like Soundiiz, and something is off.** Songs show up two or three times, a remix has replaced the version you liked, and the order is gone. It picks the best version of each song, removes the extra copies you approve, adds the songs the transfer missed if you ask, and saves everything again in the right order.

**It can't bring back your original like dates.** Spotify stamps every re-saved song with the day you run this. You get the order back, not the dates. There is no undo command either: you can like a removed song again, but it gets a new date too.

**It's new.** One full rebuild of a real library has been run with it, in December 2026: 1,028 songs, from TIDAL and YouTube Music combined, over two days, and the final check passed. That run had no extra copies to remove, so removals have only been tested with the demo's made-up songs.

## Before you start

**To try the demo**, a few minutes and no account:

- a terminal, the app where you type commands: **Terminal** on Mac and Linux, **PowerShell** on Windows
- [git](https://git-scm.com/downloads). `git --version` shows whether you have it
- [Python](https://www.python.org/downloads/) 3.10 or later. `python3 --version` shows yours (`py --version` on Windows). The one that comes with a Mac can be too old

It has been run on Mac and Linux. The Windows commands here are untested.

**To use it on your own library**, also:

- an export of your likes from your old service, as JSON or CSV. Soundiiz needs a [paid plan](https://soundiiz.com/pricing) for this: Premium was $5 for a month in December 2026
- Spotify Premium, and about 15 minutes to set up access
- a few days for a big library. Spotify limits how much an app can change, and stopped one of our runs after about 727 songs and another after 584. At that pace, 2,000 songs take three or four days, with one command to run each day

**What it touches:** your Liked Songs, never your playlists. It saves the songs in your export, adds new ones only if you ask, and removes only what's left on a list you review. Some other likes can get a new date too: see [which songs get a new date](docs/fine-tune.md#which-songs-get-a-new-date). It runs on your computer and talks only to Spotify (and TIDAL or MusicBrainz, if you ask it to).

## Quick start: try the demo

This uses made-up songs and a pretend Spotify, so nothing real can change.

1. Get the code:

   ```sh
   git clone https://github.com/gregorybchambers/songs-in-order.git
   cd songs-in-order
   ```

2. Install it in its own space. On Windows, the first two lines are `py -m venv .venv` and `.venv\Scripts\activate`:

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e .
   ```

   A line starting `Successfully installed` means it worked. A notice about a new pip release, or a box with `Please be careful with folders in your working directory`, is fine.

3. See what would change:

   ```sh
   songs-in-order plan --demo
   ```

   Look for `Re-saves: 24` and `Removals proposed: 7`.

4. Make the changes. Type `yes` when it asks. It stops partway on purpose, with `Spotify's daily limit is reached`:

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

It then lists the files the rebuild no longer needs, and asks whether to delete them. In the demo, either answer is fine.

To practice again, delete the `songs-in-order-demo` folder and go back to step 3. Use `songs-in-order plan --demo --add-missing` there to see it find songs a transfer missed.

## Step by step: your own library

[Rebuild your own library](docs/your-library.md) takes you through each task:

1. [Check your export](docs/your-library.md#1-check-your-export)
2. [Connect Spotify](docs/your-library.md#2-connect-spotify)
3. [Plan, and review what goes](docs/your-library.md#3-plan-and-review-what-goes)
4. [Rebuild your Liked Songs](docs/your-library.md#4-rebuild-your-liked-songs)
5. [Check the result](docs/your-library.md#5-check-the-result)
6. [Delete the files you no longer need](docs/your-library.md#6-delete-the-files-you-no-longer-need)

Nothing on Spotify changes until step 4, and it asks you first. To see every change on your real account without making any, run `songs-in-order apply --dry-run` after step 3.

Later: [undo a removal](docs/your-library.md#undo-a-removal), or [update or remove songs-in-order](docs/your-library.md#update-or-remove-songs-in-order).

## What you see and can do

| Command | What it does | Changes Spotify? |
|---|---|---|
| `check` | reads your export and reports what is in it | No |
| `auth` | logs you in to Spotify | No |
| `dates` | gets like dates from TIDAL | No |
| `plan` | works out what to re-save and remove | No |
| `apply` | makes the changes, and carries on where it stopped | **Yes** |
| `verify` | compares Liked Songs with the plan. When it passes, offers to delete the rebuild's files | No |

Add `--demo` to `check`, `plan`, `apply` or `verify` to practice.

Options that decide what changes, such as `--add-missing`, go with `plan`, all in one command. `apply` then follows that plan. See [every option, and the command it goes with](docs/fine-tune.md#every-option), or run `songs-in-order --help`.

**Still missing songs?** Spotify may list the artist under another name, such as an older one or one in another alphabet. Add `--musicbrainz` to `plan --add-missing`, and for each song it can't find, it asks [MusicBrainz](https://musicbrainz.org), a free music database, for the artist's other names and searches Spotify again. It is off unless you add it. It sends MusicBrainz the artist's name and link from your export, and an email address or web page that `plan` asks you for once. No song titles are sent, and nothing from Spotify. See [Find artists under another name](docs/fine-tune.md#find-artists-under-another-name).

Your files are in `songs-in-order-run/` (the demo's are in `songs-in-order-demo/`). You review two of them, `removals.csv` and `additions.csv`, before `apply`. [What each file is for](docs/your-library.md#your-files).

## When something goes wrong

- **`songs-in-order: command not found`**, or not recognized: this happens in every new terminal. Go back to the `songs-in-order` folder with `cd`, and run the `activate` line from step 2 of the quick start again.
- **`requires a different Python`**, or **`File "setup.py" or "setup.cfg" not found`**: your Python is older than 3.10. Install a newer one, delete the `.venv` folder and repeat step 2 of the quick start.
- **`Spotify's daily limit is reached`**: nothing is lost. Run the same command again after the time shown. Other apps on your Spotify developer account share the limit, so pause them.
- **`Set SPOTIFY_CLIENT_ID in .env`**: [connect Spotify](docs/your-library.md#2-connect-spotify), and run commands from the folder that holds `.env`.
- **`belongs with plan, not apply`**: nothing changed. Before a rebuild starts, run `plan` again with that option, review the files, then run `apply` on its own.
- **You need to stop partway:** press Ctrl+C, then run `apply` to carry on. The same goes for a lost connection.

Anything else during a rebuild: see [When a rebuild goes wrong](docs/your-library.md#when-a-rebuild-goes-wrong).

## Get help

Support: none. Issues may be read; nothing is promised. Spotify's and TIDAL's APIs can change or be
withdrawn at any time, and this tool may stop working without notice. Never post your export, your
`.env` or anything from `songs-in-order-run/`, which holds your listening history and your login. See
[CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Credits

Built moving a TIDAL library to Spotify, with Soundiiz handling the export and playlist transfer.
Tested with TIDAL and YouTube/YouTube Music, via Soundiiz. Any service's export with an order or like dates can be the source.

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
