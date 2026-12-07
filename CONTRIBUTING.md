# Contributing

Thanks for contributing to `ikea-obegransad-led`. Bugs and ideas go to the
[issues](https://github.com/lucaam/ikea-obegransad-led/issues); changes come
as pull requests. Contributions are licensed under the MIT License of the
project.

## Development environment

Requirements: Python 3.14 (3.13 for the tests against the oldest supported
Home Assistant), git, and optionally Node.js for commitlint (pre-commit
installs actionlint, shellcheck and zizmor by itself).

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
npm ci                                    # commitlint (optional)
pre-commit install --hook-type pre-commit --hook-type pre-push --hook-type commit-msg
```

The integration is `custom_components/ikea_obegransad_led/`:

| File | What |
| --- | --- |
| `api.py`, `websocket.py` | REST and WebSocket clients of the firmware (raise `IkeaObegransadLedError`) |
| `coordinator.py` | The state: `/api/info` polled every 30 s, WebSocket info events merged in |
| `entity.py` | Base entity (device info, unique id) and `raise_on_error` |
| `services.py` | The service actions, registered once for every lamp |
| `config_flow.py`, `__init__.py` | Setup, reconfiguration, migration of old entries |
| `translations/*.json`, `icons.json`, `services.yaml` | Texts (`en.json` is the source), icons, action fields |
| `brand/` | Icons shown by Home Assistant 2026.3+ (`python scripts/brand_icon.py`) |

## Tests

```bash
python -m pytest -q
```

The tests use no network and no lamp (the firmware is mocked), and need
100% line and branch coverage. CI runs them twice: against the latest
Home Assistant (`requirements-test.txt`) and against the oldest one
`hacs.json` allows (`requirements-test-min.txt`, Python 3.13):

```bash
python3.13 -m venv .venv-min && .venv-min/bin/pip install -r requirements-test-min.txt
.venv-min/bin/python -m pytest -q
```

Every new feature or fix comes with its tests. `tests/test_metadata.py` keeps
the services, translations (every language has every English key), icons,
brand images and versions consistent.

## Code style

- `ruff` with every rule (`.ruff.toml`, Python 3.12 syntax: the oldest one
  Home Assistant 2024.12 runs on) and `ruff format`. The ruff version is
  pinned in `requirements-lint.txt` and `.pre-commit-config.yaml`: update
  them together.
- Talk to the lamp only through `api.py` / `websocket.py`; report failures
  to the user with `HomeAssistantError` (translated: `exceptions` in
  `translations/en.json`), not just a log line.
- No new runtime requirement unless Home Assistant lacks it (`requirements`
  in `manifest.json` stays empty).
- Never change the unique id of an entity: they are in the registry of every
  installation.
- User texts go to `translations/en.json` and, translated, to the other
  languages.

```bash
pre-commit run --all-files
```

## Conventional Commits

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/)
(commitlint, `commitlint.config.mjs`). Pull requests are **squash-merged**:
the commit that lands on `main` is the **title of the pull request**, which
the `commitlint` check lints and which decides the automatic release:

- `feat: ...` → minor release
- `fix: ...`, `perf: ...`, `revert: ...`, `build(deps): ...` → patch
- breaking change: `feat!: ...` (the `!` in the title) → major (minor while
  the version is `0.y.z`). The description needs a paragraph starting with
  `BREAKING CHANGE: ` that says what users must do: it goes into the release
  notes.
- `refactor:`, `docs:`, `test:`, `chore:`, `ci:`, `style:` → no release (they
  ship with the next one)

The summary of the `commitlint` check says what the pull request releases;
`python scripts/release/version.py check-title "<title>"` does the same
locally. `scripts/commit-msg-fix.sh` (the `commit-msg` hook) shortens headers
over 120 characters and runs commitlint.

## CI

| Workflow | When | What |
| --- | --- | --- |
| `ci.yml` | pull requests; on `main` called by `release.yml`; every Monday | tests (latest and minimum Home Assistant), pre-commit, actionlint + zizmor, hassfest, HACS validation; on pull requests the release dry run (plan and zip, uploaded as the `release-dry-run` artifact to try the change in a Home Assistant) |
| `pr-title.yml` | pull requests | the title (job `commitlint`) and what merging releases |
| `release.yml` | push to `main`, manual run | the checks of `ci.yml`, then version, zip, tag and GitHub release ([RELEASE.md](RELEASE.md)) |

Actions are pinned by commit SHA and every job declares only the permissions
it uses. Renovate keeps the tools, hooks and actions up to date.

## Release

Automatic: every merge to `main` with a releasable commit publishes the zip,
the tag and the GitHub release, with no manual step. Details in
[RELEASE.md](RELEASE.md).
