# Testing

## Local checks

Run the dependency-free regression suite from the repository root.

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q wdte tests
git diff --check
```

With the development extra installed, run `.venv/bin/python -m pytest -q`. For the frontend and full browser test:

```bash
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

The browser test starts a loopback server on an ephemeral port and uses a disposable SQLite database with labeled test data. Browser screenshots are written to `test-results/screenshots`. The CI jobs use no personal credentials and send no real Telegram notifications.

## Local pre-release result

| Check | Result |
| --- | --- |
| Python 3.14.10, unittest | 72 passed |
| Frontend type check and production build | Passed |
| Dashboard DOM integration, React with API dispatcher and SQLite | Passed |
| Playwright browser flow | Blocked by the local sandbox refusing the Python loopback server |
| Online npm advisory query | Blocked by local DNS resolution |
| Pytest installation | Installed offline in the project virtual environment |

Live connector, NEXUS and Telegram diagnostics are operator checks. Their outcomes depend on local configuration and service access.

Run `scripts/wdte homologate --live` to exercise snapshot, restore, collection, analysis, ranking and holdout evaluation on a disposable copy of the operational database. See [the current acceptance report](WDTE-HOMOLOGACAO-DEFINITIVA.md) for results.
