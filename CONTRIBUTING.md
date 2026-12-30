# Contributing

Thanks for looking. This is a small personal tool shared as is; there is no promise of
review times or releases.

- Open an issue before a large change, so we can agree it fits.
- Keep the tests and the demo working. With the [quick start](README.md#quick-start-try-the-demo)
  installed, run:

  ```sh
  pip install -e ".[test]"
  pytest
  ```

  Then follow the quick start's demo to `Result: PASS`. A pull request runs both on GitHub.
- Never include anyone's real export, library data, tokens or client ids in an issue,
  test fixture or pull request. Fixtures use fictional songs only.
- Contributions are accepted under the project's license, AGPL-3.0-or-later.
