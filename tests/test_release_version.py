"""scripts/release/version.py: next version and release notes from commits."""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release" / "version.py"
GIT = shutil.which("git")
REPO_URL = "https://github.com/owner/repo"


def load_module():
    spec = importlib.util.spec_from_file_location("_release_version", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # dataclasses look the module up in sys.modules while building classes.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rv = load_module()
Bump, Version = rv.Bump, rv.Version


def change(message: str, sha: str = "a" * 40):
    return rv.parse_commit(sha, message)


def sha_of(index: int) -> str:
    """A fake commit id whose short form is the 7-digit index."""
    return f"{index:07d}".ljust(40, "0")


def plan(messages, previous="0.5.1", **kwargs):
    changes = [change(m, sha=sha_of(i)) for i, m in enumerate(messages, 1)]
    previous = Version.parse(previous) if previous else None
    existing = kwargs.pop("existing", [previous] if previous else [])
    return rv.plan_release(
        changes, sha="f" * 40, previous=previous, existing=existing, **kwargs
    )


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def test_parses_a_squash_merged_pull_request_title():
    parsed = change("fix(light): restore the brightness (#94)\n\nBody.")

    assert (parsed.type, parsed.scope, parsed.subject) == (
        "fix",
        "light",
        "restore the brightness",
    )
    assert parsed.pr == 94
    assert not parsed.breaking


def test_parses_a_header_without_scope_or_pull_request():
    parsed = change("feat: add a notify entity")

    assert (parsed.type, parsed.scope, parsed.pr) == ("feat", "", None)
    assert parsed.header == "feat: add a notify entity"


@pytest.mark.parametrize(
    "message",
    [
        "feat(services)!: drop the legacy notify service",
        "chore!: require Home Assistant 2026.1",
        "feat: new flow\n\nBREAKING CHANGE: the entries are migrated",
        "fix: x\n\nBREAKING-CHANGE: renamed a sensor",
        "fix: x\n\nSome text.\n\nBREAKING CHANGE:\nCo-authored-by: A <a@b.c>",
    ],
)
def test_detects_breaking_changes(message):
    assert change(message).breaking


def test_keeps_the_text_of_breaking_change_footers():
    parsed = change(
        "feat(sensor): rework the status (#7)\n\n"
        "BREAKING CHANGE: the status sensor reports names;\n"
        "update the automations that compare numbers.\n"
        "Refs: #6\n"
        "Co-authored-by: A <a@example.com>"
    )

    assert parsed.notes == (
        (
            "the status sensor reports names; update the automations that "
            "compare numbers."
        ),
    )


@pytest.mark.parametrize(
    "message",
    [
        "fix: mention BREAKING CHANGE: in the middle of a line",
        "docs: explain breaking change: footers",
        "feat: x\n\n* fix!: a squashed commit listed in the body",
    ],
)
def test_ignores_breaking_change_mentions_that_are_not_footers(message):
    assert not change(message).breaking


@pytest.mark.parametrize(
    ("message", "subject"),
    [
        ('Revert "feat: add a camera (#12)" (#13)', "feat: add a camera (#12)"),
        ("revert: feat: add a camera", "feat: add a camera"),
    ],
)
def test_parses_reverts(message, subject):
    parsed = change(message)

    assert parsed.type == "revert"
    assert parsed.subject == subject
    assert parsed.bump is Bump.PATCH


@pytest.mark.parametrize(
    "message",
    [
        "Update README.md",
        "Merge pull request #28 from x/y",
        "fix:missing space",
        "fix(: unbalanced",
        "WIP",
        "",
    ],
)
def test_non_conventional_commits_release_nothing(message):
    parsed = change(message)

    assert parsed.type == ""
    assert parsed.bump is Bump.NONE
    assert parsed.section == "other"


# ---------------------------------------------------------------------------
# Bump rules
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("message", "bump"),
    [
        ("feat: x", Bump.MINOR),
        ("feat(light): x (#3)", Bump.MINOR),
        ("fix: x", Bump.PATCH),
        ("perf(camera): x", Bump.PATCH),
        ("revert: x", Bump.PATCH),
        ("fix(deps): update a runtime dependency", Bump.PATCH),
        ("build(deps): bump something shipped", Bump.PATCH),
        ("build(zip): x", Bump.NONE),
        ("chore(deps): update dependency ruff to v0.18.0", Bump.NONE),
        ("ci(deps): update actions/checkout action to v7.0.2", Bump.NONE),
        ("chore: x", Bump.NONE),
        ("docs: x", Bump.NONE),
        ("ci: x", Bump.NONE),
        ("test: x", Bump.NONE),
        ("style: x", Bump.NONE),
        ("refactor: x", Bump.NONE),
        ("Feat: upper-case types still count", Bump.MINOR),
        ("refactor!: x", Bump.MAJOR),
        ("docs: x\n\nBREAKING CHANGE: y", Bump.MAJOR),
    ],
)
def test_bump_of_each_commit(message, bump):
    assert change(message).bump is bump


@pytest.mark.parametrize(
    ("previous", "messages", "expected"),
    [
        ("0.5.1", ["fix: a"], "0.5.2"),
        ("0.5.1", ["fix: a", "feat: b", "chore: c"], "0.6.0"),
        # 0.y.z: a breaking change bumps the minor version.
        ("0.5.1", ["feat!: a", "fix: b"], "0.6.0"),
        ("1.2.3", ["fix: a"], "1.2.4"),
        ("1.2.3", ["feat: a"], "1.3.0"),
        ("1.2.3", ["fix: a\n\nBREAKING CHANGE: b"], "2.0.0"),
        ("0.9.9", ["fix(deps): a"], "0.9.10"),
    ],
)
def test_next_version(previous, messages, expected):
    result = plan(messages, previous=previous)

    assert result.release
    assert str(result.version) == expected
    assert result.version.tag == f"v{expected}"


@pytest.mark.parametrize(
    "messages",
    [[], ["chore: a", "docs: b", "ci: c", "test: d", "refactor: e", "style: f"]],
)
def test_no_releasable_commit_means_no_release(messages):
    result = plan(messages)

    assert not result.release
    assert result.version is None
    assert result.outputs()["release"] == "false"
    assert result.outputs()["version"] == ""


def test_the_first_release_starts_at_0_1_0():
    result = plan(["feat: a", "fix: b"], previous=None)

    assert str(result.version) == "0.1.0"
    assert result.previous is None


@pytest.mark.parametrize(
    ("forced", "messages", "expected"),
    [
        (Bump.PATCH, [], "0.5.2"),
        (Bump.PATCH, ["chore: a"], "0.5.2"),
        # The forced level is a minimum: the commits may ask for more.
        (Bump.PATCH, ["feat: a"], "0.6.0"),
        (Bump.MINOR, ["fix: a"], "0.6.0"),
        # Literal: a forced major on 0.y.z releases 1.0.0.
        (Bump.MAJOR, ["fix: a"], "1.0.0"),
    ],
)
def test_forced_bumps(forced, messages, expected):
    assert str(plan(messages, forced=forced).version) == expected


def test_an_already_released_commit_is_not_released_again():
    assert not plan(["fix: a"], already_tagged="v0.5.1").release
    with pytest.raises(rv.ReleaseError, match="already released as v0.5.1"):
        plan(["fix: a"], already_tagged="v0.5.1", forced=Bump.PATCH)


def test_refuses_a_version_that_exists_elsewhere():
    existing = [Version.parse("0.5.1"), Version.parse("0.5.2")]

    with pytest.raises(rv.ReleaseError, match="v0.5.2 already exists as a tag outside"):
        plan(["fix: a"], existing=existing)


def test_refuses_to_release_below_a_tag_elsewhere():
    existing = [Version.parse("0.5.1"), Version.parse("1.0.0"), Version.parse("0.9.0")]

    with pytest.raises(rv.ReleaseError) as raised:
        plan(["fix: a"], existing=existing)

    assert str(raised.value).startswith(
        "v1.0.0 is higher than the next version v0.5.2 but outside the history"
    )
    assert "rebase it on main" in str(raised.value)


def test_lower_tags_elsewhere_do_not_matter():
    existing = [Version.parse("0.5.1"), Version.parse("0.5.0"), Version.parse("0.4.9")]

    assert str(plan(["feat: a"], existing=existing).version) == "0.6.0"


def test_outputs_for_the_workflow():
    outputs = plan(["feat: a"]).outputs()

    assert outputs == {
        "release": "true",
        "version": "0.6.0",
        "tag": "v0.6.0",
        "previous": "v0.5.1",
        "bump": "minor",
        "sha": "f" * 40,
    }


@pytest.mark.parametrize(
    ("text", "bump"),
    [("auto", Bump.NONE), ("patch", Bump.PATCH), ("MINOR", Bump.MINOR)],
)
def test_bump_levels_from_text(text, bump):
    assert Bump.parse(text) is bump


def test_unknown_bump_level():
    with pytest.raises(rv.ReleaseError, match="unknown bump level"):
        Bump.parse("huge")


@pytest.mark.parametrize("text", ["1.2", "v1.2.3-rc.1", "01.2.3", "latest"])
def test_versions_are_plain_semver(text):
    with pytest.raises(rv.ReleaseError):
        Version.parse(text)
    assert Version.from_tag(f"v{text}") is None


def test_versions_sort_numerically():
    tags = ["v0.10.0", "v0.9.1", "v0.9.10", "v1.0.0", "v0.2.2"]

    assert max(Version.from_tag(t) for t in tags) == Version(1, 0, 0)
    assert sorted(Version.from_tag(t) for t in tags)[1:3] == [
        Version(0, 9, 1),
        Version(0, 9, 10),
    ]
    assert Version(1, 2, 3).bumped(Bump.NONE) == Version(1, 2, 3)


def test_the_summaries():
    assert "**no release**: no feat, fix, perf, revert, build(deps) or breaking" in (
        rv.render_summary(plan(["chore: a", "build(zip): b"]))
    )
    summary = rv.render_summary(plan(["feat: a"], previous=None))
    assert "commits since the first commit: 1 (1 feat)" in summary
    assert "**release v0.1.0** (minor bump)" in summary


# ---------------------------------------------------------------------------
# Release notes
# ---------------------------------------------------------------------------
def test_release_notes_group_the_changes_by_type():
    result = plan(
        [
            "docs: explain the services (#9)",
            "fix(deps): update a runtime dependency (#8)",
            'Revert "feat: albums (#5)" (#7)',
            "perf(camera): render off the event loop (#6)",
            "fix(light): keep the brightness (#4)",
            "feat(notify): notify entity (#3)",
            (
                "feat(sensor)!: status names (#2)\n\n"
                "BREAKING CHANGE: the status sensor reports names."
            ),
            "Update something by hand",
        ]
    )

    notes = rv.render_notes(result, repo_url=REPO_URL)

    headings = [line for line in notes.splitlines() if line.startswith("### ")]
    assert headings == [
        "### Breaking changes",
        "### Features",
        "### Bug fixes",
        "### Performance",
        "### Reverts",
        "### Dependencies",
        "### Other changes",
    ]
    assert "- feat(sensor): status names ([#2](" in notes
    assert "  the status sensor reports names." in notes
    assert (
        "- **notify:** notify entity ([#3](https://github.com/owner/repo/pull/3), "
        in notes
    )
    assert f"- **camera:** render off the event loop ([#6]({REPO_URL}/pull/6), " in (
        notes
    )
    assert f"[0000004]({REPO_URL}/commit/{sha_of(4)})" in notes
    assert "- feat: albums (#5) ([#7](" in notes
    assert "- update a runtime dependency ([#8](" in notes
    assert "- docs: explain the services ([#9](" in notes
    assert "- Update something by hand (" in notes
    assert notes.endswith(f"**Full changelog**: {REPO_URL}/compare/v0.5.1...v0.6.0\n")


def test_release_notes_without_repository_url_and_with_the_asset():
    result = plan(["fix: a (#4)"], forced=Bump.PATCH)

    notes = rv.render_notes(result, asset="ikea-obegransad-led.zip")

    assert "- a (#4, 0000001)" in notes
    assert "### Install" in notes
    assert "`ikea-obegransad-led.zip`" in notes
    assert "Full changelog" not in notes


def test_release_notes_of_a_forced_release_without_changes():
    notes = rv.render_notes(plan([], forced=Bump.PATCH))

    assert "No changes since the previous release." in notes


def test_no_notes_without_a_release():
    with pytest.raises(rv.ReleaseError, match="nothing to release"):
        rv.render_notes(plan(["docs: a"]))


# ---------------------------------------------------------------------------
# Pull request titles
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("title", "impact"),
    [
        ("fix(light): restore the brightness", "a **patch** release"),
        ("feat: notify entity", "a **minor** release"),
        ("feat(services)!: drop v1", "a **major** release"),
        ("docs: typo", "**no release**"),
        ("chore(deps): update dev tools", "**no release**"),
        ('Revert "feat: albums (#5)"', "a **patch** release"),
    ],
)
def test_check_title_accepts_conventional_titles(title, impact):
    ok, explanation = rv.check_title(title)

    assert ok
    assert explanation.startswith(impact)


@pytest.mark.parametrize(
    ("title", "reason"),
    [
        ("Update README.md", "not a Conventional Commits header"),
        ("fix:no space", "not a Conventional Commits header"),
        ("fix: ", "not a Conventional Commits header"),
        ("feature: albums", "unknown type `feature`"),
        ("Fix: albums", "unknown type `Fix`"),
    ],
)
def test_check_title_rejects_other_titles(title, reason):
    ok, explanation = rv.check_title(title)

    assert not ok
    assert reason in explanation


def test_check_title_command(capsys):
    assert rv.main(["check-title", "fix(light): x"]) == 0
    assert "a **patch** release" in capsys.readouterr().out
    assert rv.main(["check-title", "nope"]) == 1
    assert "error: pull request title" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Against a real git repository
# ---------------------------------------------------------------------------
@pytest.fixture
def repo(tmp_path, monkeypatch):
    """An empty git repository; commit(message) and tag(name) helpers."""
    if GIT is None:
        pytest.skip("git is not installed")
    # Git exports GIT_DIR, GIT_INDEX_FILE, ... to hooks (pytest runs as a
    # pre-push hook): drop them, or git would use the real repository.
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    for key, value in {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "repo"
    path.mkdir()

    def git(*args):
        return subprocess.run(
            [GIT, *args], cwd=path, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q", "-b", "main")

    class Repo:
        root = path
        run = staticmethod(git)

        @staticmethod
        def commit(message):
            git("commit", "-q", "--allow-empty", "-m", message)
            return git("rev-parse", "HEAD")

        @staticmethod
        def tag(name, ref="HEAD", annotated=False):
            if annotated:
                git("tag", "-a", "-m", f"Release {name}", name, ref)
            else:
                git("tag", name, ref)

    return Repo


def test_plan_from_git_reads_the_commits_since_the_latest_reachable_tag(repo):
    repo.commit("feat: first")
    repo.tag("v0.1.0")
    repo.tag("not-a-release")
    repo.tag("v0.1.0-rc.1")
    repo.commit("feat: second")
    repo.tag("v0.2.0")
    repo.commit("fix(light): x (#12)")
    repo.commit("chore: y")
    head = repo.commit("docs: z\n\nLonger body.\n\nRefs: #3")

    result = rv.plan_from_git(rv.Git(repo.root))

    assert result.previous == Version(0, 2, 0)
    assert str(result.version) == "0.2.1"
    assert result.sha == head
    assert [c.type for c in result.changes] == ["docs", "chore", "fix"]
    assert result.changes[2].pr == 12


def test_plan_from_git_ignores_merge_commits(repo):
    repo.commit("chore: init")
    repo.tag("v0.5.1")
    repo.run("checkout", "-q", "-b", "dependabot")
    repo.commit("chore(deps): bump something")
    repo.run("checkout", "-q", "main")
    repo.run("merge", "-q", "--no-ff", "-m", "Merge pull request #28", "dependabot")

    result = rv.plan_from_git(rv.Git(repo.root))

    assert not result.release
    assert [c.header for c in result.changes] == ["chore(deps): bump something"]


def test_plan_from_git_refuses_tags_of_other_branches_in_the_way(repo):
    repo.commit("feat: first")
    repo.tag("v1.0.0")
    repo.run("checkout", "-q", "-b", "hotfix")
    repo.commit("fix: hotfix")
    repo.tag("v1.0.1")
    repo.tag("v2.0.0")
    repo.run("checkout", "-q", "main")
    head = repo.commit("feat: on main")

    with pytest.raises(
        rv.ReleaseError,
        match=f"v2.0.0 is higher than the next version v1.1.0 but outside the "
        f"history of {head[:12]}",
    ):
        rv.plan_from_git(rv.Git(repo.root))

    repo.run("tag", "-d", "v2.0.0")
    result = rv.plan_from_git(rv.Git(repo.root))
    assert result.previous == Version(1, 0, 0)
    assert str(result.version) == "1.1.0"

    repo.commit("chore: noise")
    repo.run("reset", "-q", "--hard", "HEAD~2")
    repo.commit("fix: only a fix")
    with pytest.raises(rv.ReleaseError, match="v1.0.1 already exists as a tag"):
        rv.plan_from_git(rv.Git(repo.root))


@pytest.mark.parametrize("annotated", [False, True])
def test_plan_from_git_refuses_commits_of_a_newer_release(repo, annotated):
    # "Re-run all jobs" of the run of an old commit, after newer releases.
    repo.commit("chore: init")
    repo.tag("v0.8.1", annotated=annotated)
    old = repo.commit("fix: a")
    released = repo.commit("fix: b")
    repo.tag("v0.8.2", annotated=annotated)
    repo.commit("feat: c")
    repo.tag("v0.9.0", annotated=annotated)
    repo.commit("fix: d (not released yet)")

    with pytest.raises(rv.ReleaseError) as raised:
        rv.plan_from_git(rv.Git(repo.root), ref=old)
    assert str(raised.value) == (
        f"{old[:12]} is already in the release v0.8.2, tagged on a later "
        "commit: this run is older than that release and has nothing to publish"
    )
    with pytest.raises(rv.ReleaseError, match="already in the release v0.9.0"):
        rv.plan_from_git(rv.Git(repo.root), ref=released, forced=Bump.PATCH)

    result = rv.plan_from_git(rv.Git(repo.root))
    assert (str(result.previous), str(result.version)) == ("0.9.0", "0.9.1")
    repo.tag("v0.9.1", annotated=annotated)
    assert not rv.plan_from_git(rv.Git(repo.root)).release


def test_plan_from_git_without_tags_and_with_a_tagged_head(repo):
    repo.commit("chore: init")
    repo.commit("fix: a")

    first = rv.plan_from_git(rv.Git(repo.root))
    assert str(first.version) == "0.1.0"
    assert len(first.changes) == 2

    repo.tag("v0.1.0")
    assert not rv.plan_from_git(rv.Git(repo.root)).release
    with pytest.raises(rv.ReleaseError, match="already released as v0.1.0"):
        rv.plan_from_git(rv.Git(repo.root), forced=Bump.PATCH)


def test_plan_from_git_refuses_shallow_clones(repo, tmp_path):
    repo.commit("feat: a")
    repo.commit("fix: b")
    clone = tmp_path / "clone"
    subprocess.run(
        [GIT, "clone", "-q", "--depth", "1", repo.root.as_uri(), str(clone)],
        check=True,
        capture_output=True,
    )

    with pytest.raises(rv.ReleaseError, match="shallow"):
        rv.plan_from_git(rv.Git(clone))


def test_git_errors_are_release_errors(repo):
    repo.commit("feat: a")

    with pytest.raises(rv.ReleaseError, match="git rev-parse"):
        rv.plan_from_git(rv.Git(repo.root), ref="no-such-ref")


def test_plan_command_writes_the_workflow_outputs_and_the_notes(repo, tmp_path):
    repo.commit("feat: a")
    repo.tag("v0.4.2")
    repo.commit("feat(light): b (#5)")
    outputs, notes, summary = (tmp_path / n for n in ("out", "notes.md", "sum"))
    outputs.write_text("earlier=entry\n", encoding="utf-8")

    code = rv.main(
        [
            "plan",
            "--repo",
            str(repo.root),
            "--repo-url",
            REPO_URL,
            "--asset",
            "ikea-obegransad-led.zip",
            "--github-output",
            str(outputs),
            "--notes-file",
            str(notes),
            "--summary-file",
            str(summary),
        ]
    )

    assert code == 0
    lines = outputs.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "earlier=entry"
    assert "version=0.5.0" in lines
    assert "tag=v0.5.0" in lines
    assert "release=true" in lines
    text = notes.read_text(encoding="utf-8")
    assert "- **light:** b ([#5](https://github.com/owner/repo/pull/5)" in text
    assert "`ikea-obegransad-led.zip`" in text
    assert "**release v0.5.0** (minor bump)" in summary.read_text(encoding="utf-8")


def test_plan_command_without_a_release(repo, tmp_path):
    repo.commit("docs: a")
    notes = tmp_path / "notes.md"

    assert rv.main(["plan", "--repo", str(repo.root), "--notes-file", str(notes)]) == 0
    assert not notes.exists()


def test_plan_command_reports_errors_without_a_traceback(repo, capsys, monkeypatch):
    repo.commit("feat: a")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    code = rv.main(["plan", "--repo", str(repo.root), "--ref", "nope"])

    assert code == 1
    captured = capsys.readouterr()
    assert "::error::git rev-parse" in captured.out
    assert "Traceback" not in captured.err


def test_the_repository_url_inside_github_actions(monkeypatch):
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    assert rv.default_repo_url() == REPO_URL
    monkeypatch.delenv("GITHUB_REPOSITORY")
    assert rv.default_repo_url() is None


def test_the_script_runs_standalone(repo):
    repo.commit("fix: a")

    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "plan", "--repo", str(repo.root)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "**release v0.1.0**" in result.stdout


# ---------------------------------------------------------------------------
# Notes of breaking changes from the pull request description
# ---------------------------------------------------------------------------
PR_BODY = (
    "Adds X.\r\n\r\n"
    "BREAKING CHANGE: what to do:\r\n"
    "- create the helper\r\n"
    "- update the automations that compare the\r\n"
    "  status\r\n\r\n"
    "More text."
)


def test_list_items_of_breaking_change_footers_keep_their_lines():
    parsed = change(f"feat!: x\n\n{PR_BODY}")

    expected = (
        "what to do:\n- create the helper\n"
        "- update the automations that compare the status"
    )
    assert parsed.notes == (expected,)
    notes = rv.render_notes(plan([f"feat!: x\n\n{PR_BODY}"]))
    assert "  what to do:\n  - create the helper\n  - update the" in notes


def test_breaking_changes_get_the_notes_of_their_pull_request():
    result = plan(
        [
            "feat!: squashed (#7)",
            "fix: other (#8)",
            "feat!: with footer\n\nBREAKING CHANGE: y",
        ]
    )
    asked = []

    def fetch(number):
        asked.append(number)
        return PR_BODY

    updated, warnings = rv.with_pull_request_notes(result, fetch)

    assert asked == [7]  # only breaking changes without notes, with a PR
    assert warnings == []
    assert updated.changes[0].notes[0].startswith("what to do:")
    assert updated.changes[2].notes == ("y",)


def test_an_unreadable_pull_request_leaves_the_change_without_notes():
    def fetch(number):
        msg = "HTTP Error 404"
        raise OSError(msg)

    updated, warnings = rv.with_pull_request_notes(plan(["feat!: x (#7)"]), fetch)

    assert updated.changes[0].notes == ()
    assert warnings == ["cannot read the description of #7: HTTP Error 404"]


def test_pull_request_body(monkeypatch):
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, *args):
            return b'{"body": "BREAKING CHANGE: z"}'

    def urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        return Response()

    monkeypatch.setattr(rv.urllib.request, "urlopen", urlopen)

    assert rv.pull_request_body("o/r", 7, token="t") == "BREAKING CHANGE: z"
    assert seen == {
        "url": "https://api.github.com/repos/o/r/pulls/7",
        "auth": "Bearer t",
    }
    rv.pull_request_body("o/r", 7, token=None)
    assert seen["auth"] is None
    with pytest.raises(rv.ReleaseError, match="not an HTTPS API URL"):
        rv.pull_request_body("o/r", 7, token=None, api_url="http://example.com")


@pytest.mark.parametrize(
    ("title", "body", "ok"),
    [
        ("feat!: x", PR_BODY, True),
        ("feat!: x", "No footer here.", False),
        ("feat!: x", None, True),  # no description given: title only
        ("feat: x", "", True),
        ("nope", PR_BODY, False),
    ],
)
def test_check_pull_request(title, body, ok):
    assert rv.check_pull_request(title, body)[0] is ok


def test_check_title_command_with_a_body(tmp_path, capsys):
    body = tmp_path / "body.md"
    body.write_text("Nothing to do.", encoding="utf-8")

    assert rv.main(["check-title", "feat!: x", "--body-file", str(body)]) == 1
    assert "needs a paragraph starting with `BREAKING CHANGE: `" in (
        capsys.readouterr().err
    )
    body.write_text(PR_BODY, encoding="utf-8")
    assert rv.main(["check-title", "feat!: x", "--body-file", str(body)]) == 0


def test_plan_command_with_pull_request_notes(repo, tmp_path, monkeypatch, capsys):
    repo.commit("feat: a")
    repo.tag("v0.6.0")
    repo.commit("feat!: b (#9)")
    notes = tmp_path / "notes.md"
    calls = []

    def body(repository, number, *, token, api_url):
        calls.append((repository, number, token, api_url))
        return PR_BODY

    monkeypatch.setattr(rv, "pull_request_body", body)
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.delenv("GITHUB_API_URL", raising=False)
    args = ["plan", "--repo", str(repo.root), "--notes-file", str(notes), "--pr-notes"]

    assert rv.main([*args, "--github-repository", "o/r"]) == 0
    assert calls == [("o/r", 9, "secret", "https://api.github.com")]
    assert "  - create the helper" in notes.read_text(encoding="utf-8")

    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    monkeypatch.setattr(rv, "default_repo_url", lambda: None)
    assert rv.main(args) == 1
    assert "--pr-notes needs --github-repository" in capsys.readouterr().err


def test_warnings_are_annotations_in_github_actions(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    rv._warning("careful")

    captured = capsys.readouterr()
    assert captured.out == "::warning::careful\n"
    assert captured.err == "warning: careful\n"
