# Instructions for AI agents

Home Assistant custom integration (`custom_components/ikea_obegransad_led`)
for the IKEA OBEGRÄNSAD lamp running the ph1p/ikea-led-obegraensad firmware,
distributed through HACS and the Home Assistant Marketplace.

## Before changing anything

```bash
pip install -r requirements-dev.txt
python -m pytest -q              # 100% coverage required, no network
pre-commit run --all-files       # ruff (every rule), actionlint, zizmor, schemas
```

## Rules

- Supported Home Assistant: from `homeassistant` in `hacs.json` (2024.12) to
  the latest. CI tests both ends (`requirements-test.txt`,
  `requirements-test-min.txt`); check that an API exists in 2024.12 before
  using it. `async_setup_entry` / `async_unload_entry` return booleans:
  before 2026.11 anything else is a failed setup.
- Never change entity unique ids, the domain or the keys of the config entry
  data without a migration in `async_migrate_entry` (and a new
  `ENTRY_VERSION`).
- Every user-facing text goes in `translations/en.json` and in the other
  languages (`tests/test_metadata.py` checks that they have the same keys);
  every service in `services.yaml`, `services.py`, the translations and
  `icons.json`.
- No version is committed: `manifest.json` and `const.py` keep `0.0.0`; the
  release workflow writes the tag's version into the zip.
- Commit messages and pull request titles follow Conventional Commits; pull
  requests are squash-merged and their title decides the automatic release
  (`feat` minor, `fix`/`perf`/`revert` patch, `chore`/`docs`/`ci`/... none).
  See `RELEASE.md` and `CONTRIBUTING.md`.
- Do not push, merge, tag or start a release without the explicit
  confirmation of the user.
