# songs-in-order

Rebuilds a person's Liked Songs in like order from another service's export, and removes
reviewed extra copies. Public, AGPL-3.0-or-later, no warranty, no support. `README.md` is
the user guide.

**Status:** 0.1.0. Read-only `apply --dry-run` passed on a real account; a real `apply`
hasn't been run. Don't run against a real account unless I ask.

## Guardrails

- Never open, read or commit a real export, library snapshot, run folder
  (`songs-in-order-run/`), `.env`, token or private note. Work from `tests/fixtures/` and
  `--demo` only.
- Spotify writes on a real account need my OK per run.
- `pytest` and the `--demo` sequence in `.github/workflows/ci.yml` must pass before a commit.

## Rules

- The tool's name and the repo's name never contain "Spotify".
- `README.md` keeps its "Spotify end-user terms" section word for word.
- No docs, help text or examples suggest feeding exports or library data to AI tools.
- Anything that deletes likes or resets dates goes through a file the user reviews and an
  explicit `yes`.

## Before X, read Y

- Before a release, or before changing `README.md`, CLI help or the banner: `docs/release.md`.
