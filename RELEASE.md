# Releases

Releases are **automatic**: every push to `main` (that is, every squash-merged
pull request) goes through the *Release* workflow
(`.github/workflows/release.yml`), which decides from the Conventional
Commits whether and which version to publish. No bump pull requests, no
version commits, no personal tokens: everything uses `GITHUB_TOKEN`.

## How the version is computed

The tag `vX.Y.Z` is the only record of a release. In the repository the
version is a placeholder (`0.0.0` in `manifest.json` and in `VERSION` of
`const.py`); the release writes the real one into the zip
(`scripts/release/package.py`). HACS and the Home Assistant Marketplace
install that zip (`zip_release` and `filename` in `hacs.json`) and show the
body of the GitHub release as the release notes.

The next version comes from the commits since the latest `v*` tag reachable
from `main` (`scripts/release/version.py`, tested in
`tests/test_release_version.py`):

| Commit on `main` (= pull request title) | Release |
|---|---|
| `feat: ...` | minor |
| `fix: ...`, `perf: ...`, `revert: ...` / `Revert "..."`, `build(deps): ...` | patch |
| `type!: ...` or a `BREAKING CHANGE: ...` footer | major; **minor** while the version is `0.y.z` |
| `chore`, `docs`, `ci`, `test`, `style`, `refactor`, `build` except `build(deps)` (so also `chore(deps)`, `ci(deps)`) | none |

The highest level among the commits since the last tag wins. Merge commits
are ignored.

Breaking changes come first in the notes, which Home Assistant shows in the
update of the integration. A squash merge has no commit body, so for a pull
request with `!` in the title write the text in its **description**: a
paragraph that starts with `BREAKING CHANGE: ` and says what users must do
(list items keep their lines). The `commitlint` check fails without it, and
the *Version* job puts it in the notes (`version.py plan --pr-notes`).

Preview locally (the tags are needed: `git fetch --tags`):

```bash
python scripts/release/version.py plan
python scripts/release/version.py check-title "fix(light): ..."
python scripts/release/package.py --version 1.2.3 --output /tmp/dist
```

## The workflow

```text
gate (ci.yml) ──► version ──► package ──► publish
```

1. **gate**: `ci.yml` called with `workflow_call`, the same checks as pull
   requests (tests on the latest and the minimum Home Assistant, the
   dashboard card, pre-commit, actionlint and zizmor, hassfest, HACS
   validation).
2. **version**: the next version and its notes. Without releasable commits
   the workflow stops here. It also stops, publishing nothing, when the
   commit is already in a newer release (an old run started again) or when a
   release tag outside the history of the commit is equal to or higher than
   the next version (see [Troubleshooting](#troubleshooting)).
3. **package**: the zip of that version, built from the released commit
   with the dashboard card bundled from `card/` (`npm ci`, then
   `npm run card:build`; the zip needs it) (sorted entries and fixed
   timestamps: the same commit and version give the same bytes), checked,
   and attested (GitHub artifact attestation,
   keyless Sigstore). The Sigstore bundle is kept as
   `ikea-obegransad-led.zip.sigstore.json`.
4. **publish**, the only job that makes anything public: it reads the
   release tags from GitHub again (and stops when the planned tag, or a
   higher one, exists or the tags cannot be read), then creates the tag on
   the released commit and the GitHub release with the zip, the bundle and
   the notes.

A failure before *publish* leaves nothing public: *Re-run failed jobs*
retries the same version, or the next push to `main` releases it together
with its own commits. Releases never run in parallel
(`concurrency: release`). Every job has only the permissions it needs
(`contents: write` only in *publish*; `id-token` and `attestations` only in
*package*).

Verify a release:

```bash
gh attestation verify ikea-obegransad-led.zip --repo lucaam/ikea-obegransad-led
```

## Manual run

*Actions → Release → Run workflow*, always on `main`: `bump` releases at
least that level (`patch`, `minor`, `major`), also without releasable
commits; `major` on `0.y.z` releases `1.0.0`.

```bash
gh workflow run release.yml --ref main -f bump=patch
```

## Dependencies (Renovate)

Renovate (`renovate.json`) updates the dependencies every day and merges
its updates by itself once every required check passes. The release follows
the Conventional Commit type, as for any pull request:

| What | Pull request | When merged |
| --- | --- | --- |
| Bundled into the dashboard card, so in the release zip: the `dependencies` of `package.json` (`lit`) | `fix(deps): update dashboard card dependencies`, minor and patch updates together | a **patch release** |
| Tooling: test and lint tools (`requirements-*.txt`), build tools (`devDependencies`), pre-commit hooks, GitHub Actions | `chore(deps): update tooling`, minor, patch and digest updates together | no release: the update ships with the next one |
| A major update of anything | one pull request each, `chore(deps)` or `fix(deps)` as above | not merged by Renovate: review it, merge it by hand |

- **When**: Renovate creates and updates its branches every day before
  6:00 (Europe/Rome). The checks run on the pull request; once all of them
  pass, Renovate merges it (squash) at one of its next runs, usually within
  a few hours. It merges one pull request per run.
- **A failing check** stops the merge: the pull request stays open with the
  failure, and Renovate keeps adding the next updates to it. Fix it on its
  branch, or exclude the culprit in `renovate.json` (Renovate's *Dependency
  Dashboard* issue lists what is pending).
- **3 days** pass between a new version on npm or PyPI and its update, time
  for a broken or malicious release to be pulled.
- **No approval** is needed for Renovate: the ruleset `main: reviews`, which
  requires one, lets the Renovate app bypass it (`pull_request` mode). The
  status checks of the ruleset `main` apply to Renovate too.
- The integration itself has no Python requirement (`requirements` in
  `manifest.json` is empty: aiohttp and Pillow come with Home Assistant).

`requirements-test-min.txt` (the oldest Home Assistant the tests run
against) is not updated by Renovate: raise it together with `homeassistant`
in `hacs.json`, in a `feat!:` or `fix!:` pull request if users of older
versions lose updates (HACS and the Marketplace keep offering them the last
release that supports them).

### Several merges in one release

Every releasable merge to `main` starts a release. To ship several pull
requests in one version, add `[skip ci]` to the squash commit description
(the field below the title) of all of them but the last. GitHub starts no
workflow for those pushes, and the release of the last merge contains every
commit since the last tag.

```bash
gh pr merge <number> --squash --body "[skip ci]"   # all but the last
gh pr merge <number> --squash                      # the last: releases
```

If the last merge had `[skip ci]` too, start the release by hand:
`gh workflow run release.yml --ref main -f bump=auto`.

## One-time settings on GitHub

1. *Settings → General → Pull Requests*: allow only **squash merging**, with
   *Pull request title* as the default commit message (otherwise a single
   commit's message, which no check lints, would be used).
2. *Settings → Rules → Rulesets → main*: require a pull request (no
   approvals), allow only the `squash` merge method and require the status
   checks `Tests (latest Home Assistant)`, `Tests (minimum Home Assistant)`,
   `Dashboard card`, `Python linters`, `GitHub Actions linter (actionlint)`,
   `Hassfest`, `HACS validation`, `Release dry run`, `commitlint` and
   `GitGuardian Security Checks`.
   A second ruleset, `main: reviews`, requires one approval, with the
   Renovate app in its bypass list (*For pull requests only*): Renovate
   merges its updates without a review, never without the checks.
3. *Settings → Rules → Rulesets → New tag ruleset* (recommended): name
   `release tags`, target `v*`, rules *Restrict updates*, *Restrict
   deletions* and *Block force pushes*. Nobody can move or delete the tag of
   a release, which the guard of *publish* relies on. To let only the
   workflow create `v*` tags, also enable *Restrict creations* with the
   *GitHub Actions* app in the bypass list.
4. *Settings → General*: a repository description and topics (HACS reads
   them, and the HACS action checks them), issues enabled.
5. Renovate: install the [Renovate app](https://github.com/apps/renovate) on
   the repository (or include it in an existing installation). Dependabot
   version updates are gone with `.github/dependabot.yml`; close its open
   pull requests.
6. Optional: *Settings → General → Releases → Enable release immutability*.
   Compatible with the workflow, which uploads the assets to a draft before
   publishing it.

## Troubleshooting

- *No release after the merge*: the title of the pull request was not
  releasable (`chore`, `docs`, ...: see the summary of the *Version* job) or
  the gate failed. To force one: a manual run with `bump`.
- *Package or Publish failed*: nothing was published (or, if *Publish* failed
  after creating the release, the release is complete: check the release
  page). *Re-run failed jobs* retries with the same version.
- *`vX.Y.Z exists already (released by another run)`*, *`vA.B.C is a higher
  release than vX.Y.Z`* (*Publish*) or *`... is already in the release
  vA.B.C, tagged on a later commit`* (*Version*): you re-ran a run older than
  a release that contains its commits. Nothing to do.
- *`... already exists as a tag outside the history of ...`* or *`... is
  higher than ... but outside the history of ...`*: a `v*` tag equal to or
  higher than the next version is not in the history of `main`, e.g. pushed
  by hand on another branch. Check it (`git branch -r --contains vX.Y.Z`,
  the release page). If it has no published release, delete it
  (`git push --delete origin vX.Y.Z`, disabling the tag ruleset meanwhile)
  and run the workflow again. **Do not delete the tag of a published
  release**: release above it with a manual run and a large enough `bump`.
- *`cannot read the tags of ...`*: the GitHub API did not answer and the
  guard stopped to be safe. *Re-run failed jobs* later.
