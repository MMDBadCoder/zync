# Contributing to Zync

For a bug report, include the Linux distribution, Python version, steps to reproduce, expected result and observed result. Use fictional events and remove personal data. Never post credentials, OAuth files, private dashboard URLs, calendar exports or local databases. Report sensitive issues privately to the maintainer.

## Local development

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e . pytest
.venv/bin/python -m pytest -q
XDG_STATE_HOME="$(mktemp -d)" .venv/bin/zync run --port 9898
```

The last command uses isolated temporary state. Stop any other instance before testing with the same accounts. Tests use synthetic data and mocked providers.

## Project map

- `zync/source.py` handles CalDAV requests, event identity, time zones and field mapping.
- `zync/engine.py` owns SQLite state, schedule rules, Google requests and reconciliation.
- `zync/web.py` serves the dashboard API and Google OAuth callback.
- `zync/static/` contains the browser interface. There is no JavaScript build step.
- `zync/cli.py` starts the local server, scheduler and systemd service management.

Include regression tests for changes to event identity, filtering, permissions or deletion. For interface changes include screenshots with sample data. Keep the read-only Zimbra behavior and Google ownership checks intact.
