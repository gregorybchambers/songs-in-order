---
paths:
  - "tests/**"
---

# Tests

- Fixtures use fictional songs, artists and ids only. Never paste a real export row.
- The `.gitignore` ignores `*.csv` and `*.json` except under `tests/fixtures/`; new
  fixtures go there.
- Tests run offline: use `FakeSpotify` or a stubbed `requests`, never the network.
