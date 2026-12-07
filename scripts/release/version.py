#!/usr/bin/env python3
"""Plan a release from Conventional Commits: the next version and its notes.

The release tag (``vX.Y.Z``) is the only record of a release: no version is
ever committed (manifest.json and const.py hold the placeholder 0.0.0). On
every push to ``main`` the release workflow (``.github/workflows/release.yml``)
runs ``plan``, which reads the commits since the newest release tag reachable
from the pushed commit. When they call for a release, the workflow builds the
zip of that version (``scripts/release/package.py``) and creates the tag and
the GitHub release with the notes written here. HACS and the Home Assistant
Marketplace install that zip.

What each commit releases (its header: pull requests are squash-merged, so
the header of a commit on ``main`` is the title of its pull request):

    feat                                     minor
    fix, perf, revert, build(deps)           patch
    ``type!:`` or a ``BREAKING CHANGE:`` footer
                                             major, minor while the version
                                             is 0.y.z
    build, chore, ci, docs, refactor, style, test
                                             nothing

The release bumps by the largest of them. The text of a breaking change in
the notes is its ``BREAKING CHANGE:`` footer; for a squash-merged pull
request (whose commit has no body) the ``BREAKING CHANGE:`` paragraph of
the pull request description, read from the GitHub API (``plan
--pr-notes``). ``check-title`` refuses a breaking pull request without one.

The plan refuses to release (the workflow then publishes nothing) a commit
that a newer release tag already contains (a run older than that release),
and a version that a release tag outside the history of the commit equals or
exceeds (a tag pushed by hand, or a branch behind ``main``).

Commands:

    version.py plan                   the next release (a dry run locally)
    version.py check-title "<title>"  what a pull request title releases

Only the standard library: the workflows run it before installing anything.
"""

from __future__ import annotations

import argparse
import dataclasses
import enum
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

#: Commit types of commitlint's config-conventional (commitlint.config.mjs).
TYPES = frozenset(
    {
        "build",
        "chore",
        "ci",
        "docs",
        "feat",
        "fix",
        "perf",
        "refactor",
        "revert",
        "style",
        "test",
    }
)
#: Types that release a patch version (besides `build(deps)`).
PATCH_TYPES = frozenset({"fix", "perf", "revert"})
#: Scope of dependency updates (Renovate: `chore(deps)` / `ci(deps)` for the
#: tooling, which release nothing).
DEPS_SCOPE = "deps"
#: First version when the repository has no release tag yet.
INITIAL_VERSION = "0.1.0"

RELEASE_TAG = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
HEADER = re.compile(
    r"^(?P<type>\w+)(?:\((?P<scope>[^()\r\n]*)\))?(?P<bang>!)?: (?P<subject>.*\S)$"
)
#: Title of the pull requests opened by GitHub's "Revert" button.
GITHUB_REVERT = re.compile(r'^Revert "(?P<header>.+)"$')
#: Reference GitHub appends to the title of a squash-merged pull request.
PR_REFERENCE = re.compile(r"\s+\(#(?P<number>\d+)\)$")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ?(?P<text>.*)$")
#: Start of a git trailer / Conventional Commits footer (ends a footer text).
FOOTER = re.compile(r"^[\w-]+(?:: | #)")
#: A list item in a footer text: it stays on its own line.
LIST_ITEM = re.compile(r"^[-*] ")
GITHUB_API_URL = "https://api.github.com"


class ReleaseError(Exception):
    """The release cannot be planned (reported without a traceback)."""


class Bump(enum.IntEnum):
    """Version increment, ordered: the largest one of a release wins."""

    NONE = 0
    PATCH = 1
    MINOR = 2
    MAJOR = 3

    def __str__(self) -> str:
        """``none``, ``patch``, ``minor`` or ``major``."""
        return self.name.lower()

    @classmethod
    def parse(cls, value: str) -> Bump:
        """``auto`` / ``none`` / ``patch`` / ``minor`` / ``major``."""
        name = value.strip().lower()
        if name in {"", "auto"}:
            return cls.NONE
        try:
            return cls[name.upper()]
        except KeyError:
            msg = f"unknown bump level {value!r}"
            raise ReleaseError(msg) from None


@dataclass(frozen=True, order=True)
class Version:
    """A release version ``MAJOR.MINOR.PATCH`` (no pre-release, no build)."""

    major: int
    minor: int
    patch: int

    @classmethod
    def parse(cls, text: str) -> Version:
        """``1.2.3`` or ``v1.2.3``."""
        found = cls.from_tag(text if text.startswith("v") else f"v{text}")
        if found is None:
            msg = f"{text!r} is not a version like 1.2.3"
            raise ReleaseError(msg)
        return found

    @classmethod
    def from_tag(cls, tag: str) -> Version | None:
        """The version of a release tag ``vX.Y.Z``; None for other tags."""
        match = RELEASE_TAG.match(tag)
        if match is None:
            return None
        major, minor, patch = (int(part) for part in match.groups())
        return cls(major, minor, patch)

    @property
    def tag(self) -> str:
        """The release tag of the version."""
        return f"v{self}"

    def __str__(self) -> str:
        """``MAJOR.MINOR.PATCH``."""
        return f"{self.major}.{self.minor}.{self.patch}"

    def bumped(self, bump: Bump) -> Version:
        """The next version for ``bump``."""
        if bump is Bump.MAJOR:
            return Version(self.major + 1, 0, 0)
        if bump is Bump.MINOR:
            return Version(self.major, self.minor + 1, 0)
        if bump is Bump.PATCH:
            return Version(self.major, self.minor, self.patch + 1)
        return self


@dataclass(frozen=True)
class Change:
    """One commit, as Conventional Commits sees it."""

    sha: str
    #: Lower-case type; empty for a commit that is not conventional.
    type: str
    scope: str
    subject: str
    pr: int | None = None
    breaking: bool = False
    #: Texts of the BREAKING CHANGE footers (may be empty).
    notes: tuple[str, ...] = ()

    @property
    def bump(self) -> Bump:
        """What this commit alone releases."""
        if self.breaking:
            return Bump.MAJOR
        if self.type == "feat":
            return Bump.MINOR
        if self.type in PATCH_TYPES:
            return Bump.PATCH
        if self.type == "build" and self.scope == DEPS_SCOPE:
            return Bump.PATCH
        return Bump.NONE

    @property
    def section(self) -> str:
        """Key of the release notes section listing this change."""
        if self.breaking:
            return "breaking"
        if self.scope == DEPS_SCOPE and self.type in {"fix", "build"}:
            return "deps"
        if self.type in {"feat", *PATCH_TYPES}:
            return self.type
        return "other"

    @property
    def header(self) -> str:
        """``type(scope): subject`` (no ``!``, no pull request reference)."""
        if not self.type:
            return self.subject
        scope = f"({self.scope})" if self.scope else ""
        return f"{self.type}{scope}: {self.subject}"


#: Release notes sections, in order: what users must act on comes first.
SECTIONS = (
    ("breaking", "Breaking changes"),
    ("feat", "Features"),
    ("fix", "Bug fixes"),
    ("perf", "Performance"),
    ("revert", "Reverts"),
    ("deps", "Dependencies"),
    ("other", "Other changes"),
)


def _note(parts: list[str]) -> str:
    """The lines of a footer text: wrapped lines joined, list items kept."""
    text = ""
    for part in parts:
        if not text:
            text = part
        elif LIST_ITEM.match(part):
            text += f"\n{part}"
        else:
            text += f" {part}"
    return text.strip()


def footer_notes(lines: Iterable[str]) -> tuple[bool, tuple[str, ...]]:
    """Whether the body has BREAKING CHANGE footers, and their texts."""
    found = False
    notes: list[str] = []
    current: list[str] | None = None
    for line in lines:
        match = BREAKING_FOOTER.match(line)
        if match is not None:
            found = True
            if current is not None:
                notes.append(_note(current))
            current = [match["text"].strip()]
        elif current is not None:
            if not line.strip() or FOOTER.match(line):
                notes.append(_note(current))
                current = None
            else:
                current.append(line.strip())
    if current is not None:
        notes.append(_note(current))
    return found, tuple(note for note in notes if note)


def parse_commit(sha: str, message: str) -> Change:
    """Parse a commit message (header, body and footers)."""
    lines = message.strip().splitlines() or [""]
    header = lines[0].strip()
    breaking_footer, notes = footer_notes(lines[1:])
    pr = None
    reference = PR_REFERENCE.search(header)
    if reference is not None:
        pr = int(reference["number"])
        header = header[: reference.start()]
    revert = GITHUB_REVERT.match(header)
    if revert is not None:
        return Change(sha, "revert", "", revert["header"], pr, breaking_footer, notes)
    match = HEADER.match(header)
    if match is None:
        # Not conventional: listed in the notes, never released by itself
        # (unless it declares a breaking change).
        return Change(sha, "", "", header, pr, breaking_footer, notes)
    return Change(
        sha=sha,
        type=match["type"].lower(),
        scope=(match["scope"] or "").strip(),
        subject=match["subject"].strip(),
        pr=pr,
        breaking=bool(match["bang"]) or breaking_footer,
        notes=notes,
    )


def release_bump(changes: Iterable[Change], previous: Version | None) -> Bump:
    """The bump the changes call for (a breaking change is minor on 0.y.z)."""
    bump = max((change.bump for change in changes), default=Bump.NONE)
    if bump is Bump.MAJOR and previous is not None and previous.major == 0:
        return Bump.MINOR
    return bump


@dataclass(frozen=True)
class Plan:
    """What the release workflow does for one commit."""

    sha: str
    previous: Version | None
    #: The version to publish; None when there is nothing to release.
    version: Version | None
    bump: Bump
    changes: tuple[Change, ...] = ()

    @property
    def release(self) -> bool:
        """Whether the commit is released."""
        return self.version is not None

    def outputs(self) -> dict[str, str]:
        """``$GITHUB_OUTPUT`` entries (strings, "true" / "false" flags)."""
        version = self.version
        return {
            "release": "true" if self.release else "false",
            "version": str(version) if version else "",
            "tag": version.tag if version else "",
            "previous": self.previous.tag if self.previous else "",
            "bump": str(self.bump),
            "sha": self.sha,
        }


#: What a release tag outside the history of the planned commit means.
OFF_HISTORY = (
    "on a branch, rebase it on main first; on main, that tag was pushed "
    "outside the release workflow (see RELEASE.md)"
)


def plan_release(  # noqa: PLR0913
    changes: Sequence[Change],
    *,
    sha: str,
    previous: Version | None,
    existing: Collection[Version] = (),
    already_tagged: str = "",
    forced: Bump = Bump.NONE,
) -> Plan:
    """The next release after ``previous`` for ``changes``.

    ``previous``: the highest release tag in the history of ``sha``;
    ``existing``: every release tag of the repository (in that history or
    not); ``already_tagged``: a release tag already on ``sha``; ``forced``:
    the minimum bump asked for by hand (literal: a forced major on 0.y.z
    releases 1.0.0).
    """
    bump = max(release_bump(changes, previous), forced)
    if already_tagged:
        if forced:
            msg = f"{sha[:12]} is already released as {already_tagged}"
            raise ReleaseError(msg)
        bump = Bump.NONE
    if bump is Bump.NONE:
        return Plan(sha, previous, None, bump, tuple(changes))
    version = (
        Version.parse(INITIAL_VERSION) if previous is None else previous.bumped(bump)
    )
    # The tags in the history of sha are at most `previous`: a tag from the
    # next version up is elsewhere. The workflow never publishes a version
    # below an existing release tag, so stop here and say why.
    if version in existing:
        msg = (
            f"the next version {version.tag} already exists as a tag outside "
            f"the history of {sha[:12]}: {OFF_HISTORY}"
        )
        raise ReleaseError(msg)
    higher = max((other for other in existing if other > version), default=None)
    if higher is not None:
        msg = (
            f"{higher.tag} is higher than the next version {version.tag} but "
            f"outside the history of {sha[:12]}: {OFF_HISTORY}"
        )
        raise ReleaseError(msg)
    return Plan(sha, previous, version, bump, tuple(changes))


# ---------------------------------------------------------------------------
# Release notes
# ---------------------------------------------------------------------------
def _links(change: Change, repo_url: str | None) -> str:
    refs = []
    if change.pr is not None:
        pr = f"#{change.pr}"
        refs.append(f"[{pr}]({repo_url}/pull/{change.pr})" if repo_url else pr)
    if change.sha:
        short = change.sha[:7]
        refs.append(f"[{short}]({repo_url}/commit/{change.sha})" if repo_url else short)
    return f" ({', '.join(refs)})" if refs else ""


def _entry(change: Change, section: str, repo_url: str | None) -> list[str]:
    if section in {"breaking", "other"}:
        text = change.header
    elif section == "deps" or not change.scope:
        text = change.subject
    else:
        text = f"**{change.scope}:** {change.subject}"
    lines = [f"- {text}{_links(change, repo_url)}"]
    lines.extend(f"  {line}" for note in change.notes for line in note.splitlines())
    return lines


def render_notes(
    plan: Plan, *, repo_url: str | None = None, asset: str | None = None
) -> str:
    """Markdown release notes: the changes grouped by type, how to install.

    The update entity of Home Assistant shows them (the body of the GitHub
    release), so breaking changes come first.
    """
    if plan.version is None:
        msg = "nothing to release"
        raise ReleaseError(msg)
    grouped: dict[str, list[Change]] = {key: [] for key, _ in SECTIONS}
    for change in plan.changes:
        grouped[change.section].append(change)
    lines: list[str] = []
    for key, title in SECTIONS:
        if grouped[key]:
            lines.extend([f"### {title}", ""])
            for change in grouped[key]:
                lines.extend(_entry(change, key, repo_url))
            lines.append("")
    if not plan.changes:
        lines.extend(["No changes since the previous release.", ""])
    version = plan.version
    if asset:
        install = (
            "Update from HACS or the Home Assistant Marketplace, or extract "
            f"`{asset}` into `custom_components/ikea_obegransad_led/` and "
            "restart Home Assistant."
        )
        lines.extend(["### Install", "", install, ""])
    if plan.previous and repo_url:
        compare = f"{repo_url}/compare/{plan.previous.tag}...{version.tag}"
        lines.extend([f"**Full changelog**: {compare}", ""])
    return "\n".join(lines).rstrip() + "\n"


def render_summary(plan: Plan) -> str:
    """A short Markdown account of the plan (workflow logs and summary)."""
    since = plan.previous.tag if plan.previous else "the first commit"
    counts: dict[str, int] = {}
    for change in plan.changes:
        kind = change.type or "other"
        counts[kind] = counts.get(kind, 0) + 1
    kinds = ", ".join(f"{n} {kind}" for kind, n in sorted(counts.items()))
    lines = [
        f"- commit: `{plan.sha[:12]}`",
        f"- commits since {since}: {len(plan.changes)} ({kinds or '-'})",
    ]
    if plan.version is None:
        lines.append(
            "- **no release**: no feat, fix, perf, revert, build(deps) "
            "or breaking change"
        )
    else:
        lines.append(f"- **release {plan.version.tag}** ({plan.bump} bump)")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Pull request titles
# ---------------------------------------------------------------------------
def check_pull_request(title: str, body: str | None) -> tuple[bool, str]:
    """``check_title``, and a breaking change must say what users must do.

    Its ``BREAKING CHANGE:`` paragraph (in ``body``, the description) is what
    the release notes tell users.
    """
    ok, explanation = check_title(title)
    if not ok or body is None:
        return ok, explanation
    if (
        parse_commit("", title.strip()).breaking
        and not footer_notes(body.splitlines())[1]
    ):
        return False, (
            "a breaking change (`!` in the title) needs a paragraph starting "
            "with `BREAKING CHANGE: ` in the description, saying what users "
            "must do: the release notes show it"
        )
    return ok, explanation


def pull_request_body(
    repository: str, number: int, *, token: str | None, api_url: str = GITHUB_API_URL
) -> str:
    """The description of pull request ``number`` (GitHub REST API)."""
    url = f"{api_url}/repos/{repository}/pulls/{number}"
    if not url.startswith("https://"):
        msg = f"not an HTTPS API URL: {api_url}"
        raise ReleaseError(msg)
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "release-planner",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 (https)
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return str(json.load(response).get("body") or "")


def with_pull_request_notes(
    plan: Plan, fetch: Callable[[int], str]
) -> tuple[Plan, list[str]]:
    """The notes of the squash-merged breaking changes, from their PRs.

    A squash merge has no body: the ``BREAKING CHANGE:`` paragraphs of the
    pull request description become the notes of a breaking change that has
    none. Returns the plan and warnings (a description that cannot be read
    leaves the change without notes, it does not stop the release).
    """
    warnings = []
    changes = []
    for change in plan.changes:
        if change.breaking and change.pr is not None and not change.notes:
            try:
                body = fetch(change.pr)
            except (OSError, ValueError) as err:
                warnings.append(f"cannot read the description of #{change.pr}: {err}")
            else:
                change = dataclasses.replace(  # noqa: PLW2901
                    change, notes=footer_notes(body.splitlines())[1]
                )
        changes.append(change)
    return dataclasses.replace(plan, changes=tuple(changes)), warnings


def check_title(title: str) -> tuple[bool, str]:
    """Whether a pull request title is a valid commit header, and why."""
    header = title.strip()
    if GITHUB_REVERT.match(header):
        return True, "a **patch** release (revert)"
    match = HEADER.match(header)
    if match is None:
        return False, (
            "not a Conventional Commits header `type(scope): description`, "
            "e.g. `fix(light): restore the brightness when turned on`"
        )
    kind = match["type"]
    if kind not in TYPES:
        allowed = ", ".join(sorted(TYPES))
        return False, f"unknown type `{kind}` (allowed, lower case: {allowed})"
    change = parse_commit("", header)
    impact = {
        Bump.NONE: "**no release**",
        Bump.PATCH: "a **patch** release",
        Bump.MINOR: "a **minor** release",
        Bump.MAJOR: "a **major** release (minor while the version is 0.y.z)",
    }[change.bump]
    return True, f"{impact} (`{change.header}`)"


# ---------------------------------------------------------------------------
# git
# ---------------------------------------------------------------------------
class Git:
    """The few git queries the plan needs (``repo``: the working tree)."""

    def __init__(self, repo: Path | None = None) -> None:
        """Run git in ``repo`` (default: the current directory)."""
        self.repo = repo

    def __call__(self, *args: str) -> str:
        """The output of ``git args``."""
        return self.run(*args).stdout

    def run(
        self, *args: str, ok: Collection[int] = (0,)
    ) -> subprocess.CompletedProcess[str]:
        """Run ``git args``; an exit status outside ``ok`` is an error."""
        result = subprocess.run(
            ["git", *args],
            cwd=self.repo,
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode not in ok:
            detail = result.stderr.strip() or result.stdout.strip()
            msg = f"git {' '.join(args)} failed: {detail}"
            raise ReleaseError(msg)
        return result

    def resolve(self, ref: str) -> str:
        """The commit id of ``ref``."""
        return self(
            "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"
        ).strip()

    def is_shallow(self) -> bool:
        """Whether the clone misses history."""
        return self("rev-parse", "--is-shallow-repository").strip() == "true"

    def release_tags(self, *options: str) -> dict[Version, str]:
        """Release tags (``vX.Y.Z``), filtered by `git tag` ``options``."""
        found: dict[Version, str] = {}
        for name in self("tag", "--list", *options, "v*").split():
            version = Version.from_tag(name)
            if version is not None:
                found[version] = name
        return found

    def changes(self, revisions: str) -> list[Change]:
        """The commits of ``revisions`` (newest first, merges left out)."""
        output = self("log", "-z", "--no-merges", "--format=%H%n%B", revisions)
        changes = []
        for record in output.split("\0"):
            sha, _, message = record.strip("\n").partition("\n")
            if sha:
                changes.append(parse_commit(sha, message))
        return changes


def plan_from_git(git: Git, *, ref: str = "HEAD", forced: Bump = Bump.NONE) -> Plan:
    """The release plan of commit ``ref``."""
    if git.is_shallow():
        msg = (
            "the clone is shallow: the plan needs every commit and tag "
            "(actions/checkout with fetch-depth: 0)"
        )
        raise ReleaseError(msg)
    existing = git.release_tags()
    sha = git.resolve(ref)
    here = git.release_tags("--points-at", sha)
    # A release cut from a later commit contains this one: this run is older
    # than that release (e.g. "Re-run all jobs" of an old run).
    newer = sorted(set(git.release_tags("--contains", sha)) - set(here))
    if newer:
        msg = (
            f"{sha[:12]} is already in the release {newer[0].tag}, tagged on "
            "a later commit: this run is older than that release and has "
            "nothing to publish"
        )
        raise ReleaseError(msg)
    reachable = git.release_tags("--merged", sha)
    previous = max(reachable, default=None)
    revisions = f"{reachable[previous]}..{sha}" if previous else sha
    return plan_release(
        git.changes(revisions),
        sha=sha,
        previous=previous,
        existing=existing,
        already_tagged=", ".join(here[version] for version in sorted(here)),
        forced=forced,
    )


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
def default_repo_url() -> str | None:
    """``https://github.com/<owner>/<repo>`` inside GitHub Actions."""
    server = os.environ.get("GITHUB_SERVER_URL")
    repository = os.environ.get("GITHUB_REPOSITORY")
    return f"{server}/{repository}" if server and repository else None


def _append(path: Path | None, text: str) -> None:
    if path is not None:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(text)


def _warning(message: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning::{message}")
    print(f"warning: {message}", file=sys.stderr)


def _error(message: str) -> int:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error::{message}")
    print(f"error: {message}", file=sys.stderr)
    return 1


def command_plan(args: argparse.Namespace) -> int:
    """``plan``: print the plan, write the workflow outputs and the notes."""
    plan = plan_from_git(Git(args.repo), ref=args.ref, forced=Bump.parse(args.bump))
    summary = render_summary(plan)
    print(summary)
    _append(args.summary_file, f"### Release plan\n\n{summary}\n")
    outputs = "".join(f"{key}={value}\n" for key, value in plan.outputs().items())
    _append(args.github_output, outputs)
    if plan.release and args.pr_notes:
        if not args.github_repository:
            msg = "--pr-notes needs --github-repository (or GITHUB_REPOSITORY)"
            raise ReleaseError(msg)
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        api_url = os.environ.get("GITHUB_API_URL") or GITHUB_API_URL
        plan, warnings = with_pull_request_notes(
            plan,
            lambda number: pull_request_body(
                args.github_repository, number, token=token, api_url=api_url
            ),
        )
        for warning in warnings:
            _warning(warning)
    if plan.release:
        notes = render_notes(plan, repo_url=args.repo_url, asset=args.asset)
        print(notes)
        if args.notes_file is not None:
            args.notes_file.write_text(notes, encoding="utf-8")
    return 0


def command_check_title(args: argparse.Namespace) -> int:
    """``check-title``: whether a pull request title is valid, and its release."""
    body = args.body_file.read_text(encoding="utf-8") if args.body_file else None
    ok, explanation = check_pull_request(args.title, body)
    if ok:
        print(f"Once squash-merged, this pull request makes {explanation}.")
        return 0
    return _error(f"pull request title: {explanation}")


def build_parser() -> argparse.ArgumentParser:
    """The command line."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog="Bump rules and workflow: see the module docstring and RELEASE.md.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    plan = commands.add_parser("plan", help="the next release of a commit")
    plan.add_argument("--repo", type=Path, help="git working tree (default: cwd)")
    plan.add_argument("--ref", default="HEAD", help="commit to release (HEAD)")
    plan.add_argument(
        "--bump",
        default="auto",
        choices=["auto", "patch", "minor", "major"],
        help="minimum bump: release at least this level (auto: from commits)",
    )
    plan.add_argument("--repo-url", default=default_repo_url())
    plan.add_argument("--asset", help="release asset named in the notes")
    plan.add_argument(
        "--pr-notes",
        action="store_true",
        help="breaking changes: notes from their pull request (GitHub API)",
    )
    plan.add_argument(
        "--github-repository",
        default=os.environ.get("GITHUB_REPOSITORY"),
        help="owner/name for --pr-notes (default: GITHUB_REPOSITORY)",
    )
    plan.add_argument("--notes-file", type=Path, help="write the release notes")
    plan.add_argument("--github-output", type=Path, help="append key=value lines")
    plan.add_argument("--summary-file", type=Path, help="append a Markdown summary")
    plan.set_defaults(handler=command_plan)

    title = commands.add_parser("check-title", help="lint a pull request title")
    title.add_argument("title")
    title.add_argument(
        "--body-file", type=Path, help="the description: checked for breaking changes"
    )
    title.set_defaults(handler=command_check_title)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run a command; errors are reported without a traceback."""
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except ReleaseError as exc:
        return _error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
