#!/usr/bin/env python3
"""
Generate the repository CHANGELOG from Git history.

Releases are identified by version tags. Commits between tags are grouped
into release notes; commits after the latest tag appear under Unreleased.

Usage:
    python scripts/generate_changelog.py
    python scripts/generate_changelog.py --check
    python scripts/generate_changelog.py --stage
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "CHANGELOG"

FIELD_SEPARATOR = "\x1f"
RECORD_SEPARATOR = "\x1e"

APP_NAME = "Sowcrates Farm Management"

# Recognise normal version tags, including prereleases.
VERSION_TAG = re.compile(r"^v?\d+\.\d+(?:\.\d+)?(?:[-+][0-9A-Za-z.-]+)?$")

# Conventional commit type -> release-note category.
TYPE_GROUPS = {
    "feat": "Features",
    "fix": "Bug Fixes",
    "perf": "Improvements",
    "refactor": "Improvements",
    "docs": "Other Changes",
    "test": "Other Changes",
    "style": "Other Changes",
    "build": "Other Changes",
    "ci": "Other Changes",
    "chore": "Other Changes",
    "revert": "Other Changes",
}

SECTION_ORDER = (
    "Breaking Changes",
    "Features",
    "Bug Fixes",
    "Improvements",
    "Other Changes",
)

COMMIT_PATTERN = re.compile(
    r"^(?P<type>[a-zA-Z]+)"
    r"(?:\((?P<scope>[^)]+)\))?"
    r"(?P<breaking>!)?:\s*(?P<summary>.+)$"
)


def _git(*args: str, check: bool = True) -> str:
    """Run a Git command from the repository root."""

    result = subprocess.run(
        ["git", "-C", str(ROOT), *args],
        check=check,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _escape(value: str) -> str:
    """Escape Markdown characters in commit-provided text."""

    for char in ("\\", "`", "*", "_", "[", "]", "<", ">"):
        value = value.replace(char, f"\\{char}")

    return value


def _github_repo() -> str | None:
    """Return the GitHub repository URL if origin points to GitHub."""

    remote = _git("remote", "get-url", "origin", check=False)

    if not remote:
        return None

    match = re.search(
        r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$",
        remote,
    )

    return f"https://github.com/{match.group(1)}" if match else None


def _version_tags() -> list[str]:
    """Return reachable version tags in ascending version order."""

    tags = _git(
        "tag",
        "--merged",
        "HEAD",
        "--sort=version:refname",
    ).splitlines()

    return [tag for tag in tags if VERSION_TAG.fullmatch(tag)]


def _tag_dates() -> dict[str, str]:
    """
    Get release dates.

    Annotated tags use their tagger date; lightweight tags use
    the date of the commit they reference.
    """

    output = _git(
        "for-each-ref",
        "--format=%(refname:short)%00%(creatordate:short)",
        "refs/tags",
    )

    dates = {}

    for line in output.splitlines():
        tag, separator, committed_on = line.partition("\0")

        if separator:
            dates[tag] = committed_on

    return dates


def _format_date(value: str) -> str:
    """Format ISO dates like 'Nov 23, 2026'."""

    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return value

    return f"{parsed.strftime('%b')} {parsed.day}, {parsed.year}"


def _extra_tag_labels(decoration: str, release_tag: str | None) -> str:
    """Keep additional tag decorations without displaying branch names."""

    refs = decoration.strip().strip(" ()").split(",")
    tags = []

    for ref in refs:
        ref = ref.strip()

        if not ref.startswith("tag: "):
            continue

        tag = ref.removeprefix("tag: ")

        if tag != release_tag:
            tags.append(tag)

    if not tags:
        return ""

    return " · " + ", ".join(f"`{tag}`" for tag in tags)


def _collect_commits(
    revision: str,
    release_tag: str | None = None,
) -> dict[str, list[tuple[str, str, str, str, str]]]:
    """
    Collect commits from a Git revision range.

    The format retains Git decorations, commit subjects, scopes and hashes.
    """

    pretty = (
        f"%H{FIELD_SEPARATOR}"
        f"%h{FIELD_SEPARATOR}"
        f"%d{FIELD_SEPARATOR}"
        f"%s{RECORD_SEPARATOR}"
    )

    output = _git(
        "log",
        "--no-merges",
        "--decorate=short",
        f"--format={pretty}",
        revision,
    )

    groups = defaultdict(list)

    for record in output.split(RECORD_SEPARATOR):
        record = record.strip()

        if not record:
            continue

        try:
            full_hash, short_hash, decoration, subject = record.split(
                FIELD_SEPARATOR, 3
            )
        except ValueError:
            continue

        match = COMMIT_PATTERN.match(subject)

        if match:
            commit_type = match.group("type").lower()
            scope = _escape((match.group("scope") or "").strip())
            summary = match.group("summary").strip()

            section = (
                "Breaking Changes"
                if match.group("breaking")
                else TYPE_GROUPS.get(commit_type, "Other Changes")
            )
        else:
            scope = ""
            summary = subject.strip()
            section = "Other Changes"

        if not summary:
            continue

        summary = _escape(summary)
        summary = summary[0].upper() + summary[1:]

        groups[section].append(
            (
                scope,
                summary,
                short_hash,
                full_hash,
                decoration,
            )
        )

    return groups


def _append_release(
    lines: list[str],
    version: str,
    committed_on: str | None,
    groups: dict,
    repo: str | None,
    previous_tag: str | None = None,
) -> None:
    """Render one release block."""

    if version == "Unreleased":
        lines.extend(["## Unreleased", ""])
    elif repo:
        lines.extend(
            [
                f"## [{version}]({repo}/releases/tag/{version})",
                "",
            ]
        )
    else:
        lines.extend([f"## {version}", ""])

    if committed_on:
        lines.extend([_format_date(committed_on), ""])

    for section in SECTION_ORDER:
        entries = groups.get(section)

        if not entries:
            continue

        lines.extend([f"#### <p> </p>", ""])
        lines.extend([f"#### {section}", ""])

        for scope, summary, short_hash, full_hash, decoration in entries:
            prefix = f"**{scope}:** " if scope else ""

            if repo:
                commit_link = f"[`{short_hash}`]({repo}/commit/{full_hash})"
            else:
                commit_link = f"`{short_hash}`"

            extra_tags = _extra_tag_labels(decoration, version)

            lines.append(f"- {prefix}{summary} ({commit_link}){extra_tags}")

        lines.append("")

    if previous_tag:
        comparison = f"{previous_tag}...{version}"

        if repo:
            comparison_link = f"[{comparison}]({repo}/compare/{comparison})"
        else:
            comparison_link = f"`{comparison}`"

        lines.extend(
            [
                f"<i>Full changelog: {comparison_link}</i>",
                "",
            ]
        )


def build_changelog() -> str:
    """Build the complete release-oriented changelog."""

    repo = _github_repo()
    tags = _version_tags()
    dates = _tag_dates()

    lines = [
        "# Changelog",
        "",
        f"Notable changes to {APP_NAME}, straight from the Git history.",
        "",
    ]

    if repo:
        lines.extend(
            [
                f"[GitHub Releases]({repo}/releases)",
                "",
            ]
        )

    # Anything after the latest release belongs to Unreleased.
    if tags:
        unreleased = _collect_commits(f"{tags[-1]}..HEAD")
    else:
        unreleased = _collect_commits("HEAD")

    if unreleased:
        _append_release(
            lines,
            version="Unreleased",
            committed_on=None,
            groups=unreleased,
            repo=repo,
        )

    # Render completed releases, newest first.
    for index in reversed(range(len(tags))):
        version = tags[index]
        previous_tag = tags[index - 1] if index > 0 else None

        revision = f"{previous_tag}..{version}" if previous_tag else version

        groups = _collect_commits(revision, release_tag=version)

        if not groups:
            continue

        committed_on = dates.get(version) or _git("log", "-1", "--format=%cs", version)

        _append_release(
            lines,
            version=version,
            committed_on=committed_on,
            groups=groups,
            repo=repo,
            previous_tag=previous_tag,
        )

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if CHANGELOG differs from generated output",
    )

    parser.add_argument(
        "--stage",
        action="store_true",
        help="git add CHANGELOG after generating it",
    )

    args = parser.parse_args()

    content = build_changelog()
    current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""

    if args.check:
        if current != content:
            print("CHANGELOG is out of date.")
            return 1

        return 0

    if current != content:
        TARGET.write_text(content, encoding="utf-8")

    if args.stage:
        subprocess.run(
            ["git", "-C", str(ROOT), "add", "--", TARGET.name],
            check=True,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
