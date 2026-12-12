# Releases and public text

## Decided

- License AGPL-3.0-or-later. Copyright holder: Gregory B. Chambers.
- Scope: Liked Songs only (date-order rebuild plus removal of reviewed extra copies).
  Playlists are left to the transfer service.
- Source is any ordered or dated export. TIDAL via Soundiiz is the worked example, and
  Soundiiz is credited as the facilitator, not a dependency.
- Bring your own Spotify developer app (Authorization Code with PKCE, loopback redirect).
  Setup steps link to Spotify's and Soundiiz's own guides instead of copying them.
- Spotify Developer Terms: the name, README and AI rules in `CLAUDE.md` come from them.
- Contributions: don't merge an outside pull request without asking me first.

## Releasing

1. Update `CHANGELOG.md` and the version in `pyproject.toml` and `songs_in_order/__init__.py`.
2. CI green on `main`.
3. Tag `vX.Y.Z` and publish a GitHub pre-release until a real `apply` has been run end to end.

State: 0.1.0 changelog is open as PR 2; no tag yet.
