---
paths:
  - "songs_in_order/**"
---

# Package invariants (why the code is the way it is)

- Spotify apps can't set like dates; a save lands on top with the current time. That is
  why the rebuild saves oldest first, one per `pace()`.
- Likes older than the export's first like are never touched.
- Writes go through `PUT`/`DELETE /me/library` (at most `MAX_IDS` per call). The old
  `/me/tracks` writes return 403 for new apps; `GET /me/tracks` still lists `added_at`.
- The daily quota is small and unpublished, so a real library takes several days. On 429
  `QUOTA_EXCEEDED`, stop with `QuotaExceeded` and let the next run resume from `run_log.csv`.
- `FakeSpotify` and `SpotifyBackend` share the `Backend` protocol. A change to one needs
  the same change in the other, or the demo stops proving anything.
