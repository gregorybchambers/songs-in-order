# Rebuild your own library

Six steps, from your export to a checked result and a clean folder, and how to undo. Do the [quick start](../README.md#quick-start-try-the-demo) first. You don't need to transfer your likes to Spotify beforehand. If you have started a transfer, let it finish.

Each time you come back, open a terminal in the `songs-in-order` folder and run `source .venv/bin/activate` (on Windows, `.venv\Scripts\activate`).

## 1. Check your export

1. Export your liked songs from your **old** service as JSON or CSV. In Soundiiz, select the songs, choose **Export as File**, then **JSON**, then **Download File** ([Soundiiz guide](https://soundiiz.com/tutorial/export-soundiiz-to-json)). Keep the order: newest like first.
2. Move the file into the `songs-in-order` folder. These examples call it `my_export.json`.
3. Run:

   ```sh
   songs-in-order check --source my_export.json
   ```

**You should see:** the number of songs on the `rows` line, how many have a like date, and a `Next:` line.

- **No like dates?** It still works from the file's order, but read the warning in [step 3](#3-plan-and-review-what-goes) about older likes. From TIDAL, you can [fetch the real dates](fine-tune.md#get-real-like-dates-from-tidal) after step 2.
- **A CSV file, and `its dates don't say their time zone`?** If the dates are in your local time, add your time zone to `check` and `plan`, such as `--csv-tz Europe/Paris`. Otherwise a like close to midnight can land on the wrong day.

## 2. Connect Spotify

Spotify asks each person to register their own "app". It is only a form, and gives you an id that lets this tool log in as you.

1. Log in to the [Spotify developer dashboard](https://developer.spotify.com/dashboard) with your Premium account and choose **Create app** ([Spotify's instructions](https://developer.spotify.com/documentation/web-api/concepts/apps)).
2. Enter any name and description. Under **Redirect URI**, enter exactly `http://127.0.0.1:8888/callback`. Spotify does not accept `localhost`. Accept the terms and choose **Save**.
3. Copy the **Client ID** from the page that opens. You don't need the client secret.
4. Make your settings file, in the `songs-in-order` folder. On Windows, use `copy` in place of `cp`:

   ```sh
   cp .env.example .env
   ```

5. Open `.env` in a text editor: `open -e .env` on Mac, `notepad .env` on Windows. Its name starts with a dot, so file windows may hide it. Paste the id right after `SPOTIFY_CLIENT_ID=`, and save.
6. Run this, and approve in the browser:

   ```sh
   songs-in-order auth
   ```

**You should see:** `Spotify login done. You can close this tab.` in the browser, and `Spotify login saved.` in the terminal. It lasts about six months.

## 3. Plan, and review what goes

`plan` never changes Spotify. Do this step shortly before step 4: songs you like in between end up below the rebuilt ones.

**No dates in your export, and you liked songs on Spotify before the transfer?** Add `--keep-before` and the day the transfer began, such as `--keep-before 2026-11-20`. Without it, older likes that are also in your export lose their dates. `plan` counts them on a `WARNING` line, with the date to use when it found your transfer.

Put every option you need in the same `plan` command. Each run starts over, so an option you leave out no longer counts.

1. Run one of these. If your likes aren't on Spotify yet, or the transfer missed some:

   ```sh
   songs-in-order plan --source my_export.json --add-missing
   ```

   This looks up every song you haven't liked on Spotify, usually one to ten searches each. If it stops at the daily limit, run the same command again after the time it shows, and it carries on.

   A line at the bottom counts the songs and names any wait, such as `Spotify asked for a pause`. If it hasn't changed for two minutes, press Ctrl+C and run the same command again. Songs already looked up are kept.

   When the lookup is done, it asks about each song it left out that has a near match, such as another length or mix. It shows both versions, a link to listen, and the songs yours would go between:

   | Type | What happens |
   |---|---|
   | `y` | The song joins the plan, at the place where you liked it. `apply` then saves it there with the rest |
   | `n` | It is left out, and that match isn't offered again |
   | Enter | It is left out for now. The next `plan` asks again |
   | `q` | No more questions this time. Your answers so far are kept |

   To change an answer later, see [Match a song by hand](fine-tune.md#match-a-song-by-hand).

   If you only want to put the songs already in Liked Songs in order:

   ```sh
   songs-in-order plan --source my_export.json
   ```

2. Check the order. `First saves (oldest)` should name your oldest likes, and `Last saves (newest)` your latest. If they are the wrong way round, export again with the newest like first.
3. Look at `songs-in-order-run/unmatched.csv` for songs that won't be saved because no match was found. `liked_at` (in UTC) and `length` help you recognize them. If the artist may have another name on Spotify, [look it up with `--musicbrainz`](fine-tune.md#find-artists-under-another-name). If you want to [match some by hand](fine-tune.md#match-a-song-by-hand), do it now and run `plan` again before steps 4 and 5.
4. If you used `--add-missing`, open `songs-in-order-run/additions.csv`. Each row shows the song found on Spotify and, under `in_export`, the one in your export. A number under `seconds_off` means Spotify's version is that much longer (+) or shorter (-), so check those first. **Delete the row of any song you don't want added**, and save the file.
5. Open `songs-in-order-run/removals.csv`. **Delete the row of any song you want to keep**, and save the file. Read the `other version` rows closely: one may be the only version of that song you have.

Keep both files as CSV with commas, under the same name, with the first row as it is. Edit them last. Running `plan` again replaces them, but never `overrides.csv` or `declined.csv`, which hold your answers and the songs you match by hand.

**You should see:** a summary with lines like these, from the demo:

```
Re-saves: 24 (each gets today's date; order is what's preserved)
Removals proposed: 7 (extra copy of the same mix: 6, other version: 1); transfer taken to start 2026-11-20 10:00 UTC. If that's wrong, run plan again with --since YYYY-MM-DD
Source songs without a match: 2 (see songs-in-order-demo/unmatched.csv; run plan with --add-missing to look for them on Spotify)
Export songs left as they are: 1 (already liked before the cutoff, or the same track as another row; see songs-in-order-demo/kept.csv)
Export songs accounted for: 24 of 24
Untouched likes: 4
```

With `--add-missing` there is also a `New likes` line. If you never ran a transfer, `no transfer burst found` is what you want to see: there are no copies to remove.

`Export songs accounted for` should show the same number twice. If it doesn't, don't run `apply`. A song you can't find in the other files is in `kept.csv`, with the reason. Usually you had already liked it before the date on the `Mode` line, so it keeps its place and date.

If the transfer date is not when yours happened, [set it yourself](fine-tune.md#remove-copies-from-one-transfer-only).

## 4. Rebuild your Liked Songs

**This changes your real library, and your original like dates can't be restored.** Once it has started, you can't change the plan: `plan` stops, because songs already re-saved have new dates. Finish your review first.

1. See every change first, without making any:

   ```sh
   songs-in-order apply --dry-run
   ```

   It names songs by Spotify id; `plan.csv` has their titles. It ends with `Dry run finished; nothing on Spotify changed.`

2. Start the rebuild:

   ```sh
   songs-in-order apply
   ```

3. Read the counts, then type `yes`. It asks only once: later runs carry on without asking. It saves a snapshot, removes the songs left in `removals.csv`, and saves the rest in order, about one song per second.
4. If it stops at the daily limit, run `songs-in-order apply` again after the time it shows. It carries on from the next song.

**You should see:** `Done. Run verify to check the result.`

## 5. Check the result

1. Run:

   ```sh
   songs-in-order verify
   ```

2. In Spotify, sort Liked Songs by **Date added**.

**You should see:** `Result: PASS`, and your songs in the order you liked them. If you unliked a song since, the report lists it as missing, which is fine. `The rebuild isn't finished` means `apply` has songs left: run it until it says `Done`.

## 6. Delete the files you no longer need

[Spotify's terms](https://developer.spotify.com/terms) say to delete its data once you no longer need it. When the result is `PASS` and every song is saved, `verify` offers to do that.

**This can't be undone.** It deletes the undo record (`run_log.csv`), the list of your likes with their original dates (`snapshot.json`), and everything else in [Your files](#your-files) except `plan.csv`. That one stays, in case you [combine it with another export](fine-tune.md#combine-several-exports) later.

1. Look through Liked Songs. If you want a removed song back, [undo the removal](#undo-a-removal) first.
2. Copy anything you still want from `songs-in-order-run/unmatched.csv`, such as songs to look for by hand.
3. Run `songs-in-order verify`, read the list of files, and type `yes`. Press Enter to keep them for now. Nothing is deleted unless you type `yes`.

**You should see:** `Deleted`, and the number of files.

## Undo a removal

There is no undo command, but you can like a removed song again. Do this before you [delete the rebuild's files](#6-delete-the-files-you-no-longer-need).

1. Find the song in `songs-in-order-run/run_log.csv`, on a row that starts with `remove`, and copy its `spotify_id`.
2. Open `https://open.spotify.com/track/` followed by that id, and like the song.

**You should see:** the song at the top of Liked Songs, with today's date. `snapshot.json` lists every like as it was before the rebuild.

## When a rebuild goes wrong

- **`No plan in songs-in-order-run/. Run plan first.`**: run `plan`, from the same folder as before. If you gave `plan` a `--workdir`, give the same one to `apply` and `verify`.
- **`no transfer burst found`**: it could not tell when your transfer happened, so it proposes no removals. If you never used a transfer service, that is right. If you did, [give it the date](fine-tune.md#remove-copies-from-one-transfer-only).
- **`The rebuild in songs-in-order-run/ is finished and its files were deleted`**: there is nothing left to do. For a new rebuild, run `plan` with `--workdir` and a new folder name, so your old `plan.csv` stays.
- **`A rebuild has already started in songs-in-order-run/`**: `plan` changed nothing. Finish with `apply`. For a separate rebuild, add `--workdir` and a new folder name to every command, starting with `auth`: the Spotify login is kept in that folder.
- **`plan.csv is from a finished rebuild`**: `plan` would have replaced it. Use `--workdir` as above, or delete the file if you won't [combine it with another export](fine-tune.md#combine-several-exports).
- **`no spotify_id column`**: a spreadsheet app saved the file in another format. Save it as CSV with commas and its first row, or run `plan` again if the rebuild hasn't started.
- **`actions failed`**: run `apply` again to retry them. If the same songs fail every time, Spotify may no longer have them.
- **`CHECK THE ITEMS ABOVE`**: `verify` found a difference and lists it above that line. Songs you unliked since are fine. So are songs out of place if you used `--leave-late-likes`.
- **You liked new songs between runs:** `apply` moves them back to the top at the end.

Install, login and daily limit problems are in the [README](../README.md#when-something-goes-wrong).

## Update or remove songs-in-order

**To update**, finish any rebuild first. Then, in the `songs-in-order` folder with `activate` run:

```sh
git pull
pip install -e .
```

**You should see:** `Successfully installed`. Your export, `.env` and `songs-in-order-run/` stay as they are.

**To remove it:**

1. Delete the `songs-in-order` folder. Your plans, logs, Spotify login and the list of your old likes are all inside it, so [check the result](#5-check-the-result) first.
2. Remove the app's access on your [Spotify apps page](https://www.spotify.com/account/apps/).

Your Liked Songs stay as they are.

## Your files

These are in `songs-in-order-run/`. After `verify` passes, it offers to delete all of them except `plan.csv`.

| File | What it's for |
|---|---|
| `plan.csv` | every planned change, in order. Editing it does nothing. Kept when you delete the rest |
| `additions.csv` | new songs that `--add-missing` will add. You edit this one |
| `removals.csv` | songs to remove. You edit this one |
| `overrides.csv` | near matches you said yes to, and matches you [chose by hand](fine-tune.md#match-a-song-by-hand) |
| `declined.csv` | near matches you said no to, so `plan` doesn't ask again |
| `kept.csv` | songs in your export that were left as they are |
| `unmatched.csv` | songs in your export that won't be saved, because no match was found |
| `snapshot.json` | your likes before the rebuild, with their original dates |
| `run_log.csv` | everything done so far. It needs this to resume |
| `lookups.jsonl` | what `--add-missing` found so far. It needs this to resume |
| `verify_report.md` | the last check |
