"""Generate release notes and create or update a GitHub draft release."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
import re
import subprocess
from typing import Literal
import urllib.error
import urllib.request

BumpType = Literal["major", "minor", "patch"]

_BUMP_RANK: dict[BumpType, int] = {"patch": 0, "minor": 1, "major": 2}
_INTERNAL_CI_KEYWORDS = ("workflow", "github action", ".github", "ci:", "draft release")
_BREAKING_PREFIX_RE = re.compile(r"^[a-z]+(\([^)]+\))?!:")
_CONVENTIONAL_PREFIX_RE = re.compile(r"^[a-z]+(\([^)]+\))?!?:\s*", re.IGNORECASE)
_FEAT_RE = re.compile(r"^feat(\([^)]+\))?!?:", re.IGNORECASE)
_FIX_RE = re.compile(r"^fix(\([^)]+\))?!?:", re.IGNORECASE)
_STYLE_RE = re.compile(r"^(style|refactor)(\([^)]+\))?!?:", re.IGNORECASE)
_DOCS_RE = re.compile(r"^docs(\([^)]+\))?!?:", re.IGNORECASE)
_CHORE_RE = re.compile(r"^(chore|ci|test|perf)(\([^)]+\))?!?:", re.IGNORECASE)


@dataclass
class CommitSummary:
    """Categorized commit subjects and bump signals since the latest release tag."""

    features: list[tuple[str, str]] = field(default_factory=list)
    fixes: list[tuple[str, str]] = field(default_factory=list)
    styles: list[tuple[str, str]] = field(default_factory=list)
    docs: list[tuple[str, str]] = field(default_factory=list)
    chores: list[tuple[str, str]] = field(default_factory=list)
    others: list[tuple[str, str]] = field(default_factory=list)
    has_breaking: bool = False
    has_feature: bool = False


def parse_semver(tag: str) -> tuple[int, int, int] | None:
    """Parse a vX.Y.Z or X.Y.Z tag string into a three-integer tuple."""
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)$", tag.strip())
    if not match:
        return None
    major, minor, patch = map(int, match.groups())
    return major, minor, patch


def _is_internal_ci_message(subject: str) -> bool:
    lower = subject.lower().strip()
    return any(keyword in lower for keyword in _INTERNAL_CI_KEYWORDS)


def _bump_for_subject(subject: str) -> BumpType:
    lower = subject.lower().strip()
    if not lower:
        return "patch"
    if "breaking change" in lower or _BREAKING_PREFIX_RE.match(lower):
        return "major"
    if _FEAT_RE.match(lower) and not _is_internal_ci_message(lower):
        return "minor"
    return "patch"


def _max_bump(left: BumpType, right: BumpType) -> BumpType:
    return left if _BUMP_RANK[left] >= _BUMP_RANK[right] else right


def clean_commit_desc(desc: str) -> str:
    """Strip conventional commit prefix and capitalize the leading character."""
    cleaned = _CONVENTIONAL_PREFIX_RE.sub("", desc.strip())
    if not cleaned:
        return ""
    return cleaned[:1].upper() + cleaned[1:]


def classify_commits(raw_commit_lines: list[str]) -> CommitSummary:
    """Group `<sha> <subject>` git log lines and detect major/minor signals."""
    summary = CommitSummary()
    for raw_line in raw_commit_lines:
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(" ", 1)
        sha = parts[0]
        subject = parts[1] if len(parts) == 2 else ""
        lower = subject.lower().strip()

        if (
            lower.startswith("merge pull request")
            or lower.startswith("merge branch")
            or lower.startswith("merge remote-tracking")
        ):
            continue

        bump = _bump_for_subject(subject)
        if bump == "major":
            summary.has_breaking = True
        elif bump == "minor":
            summary.has_feature = True

        if _FEAT_RE.match(lower):
            summary.features.append((sha, subject))
        elif _FIX_RE.match(lower):
            summary.fixes.append((sha, subject))
        elif _STYLE_RE.match(lower):
            summary.styles.append((sha, subject))
        elif _DOCS_RE.match(lower):
            summary.docs.append((sha, subject))
        elif _CHORE_RE.match(lower):
            summary.chores.append((sha, subject))
        else:
            summary.others.append((sha, subject))

    return summary


def compute_bump_type(pr_title: str, summary: CommitSummary) -> BumpType:
    """Compute highest SemVer bump from PR title and underlying commits."""
    commit_bump: BumpType = (
        "major" if summary.has_breaking else "minor" if summary.has_feature else "patch"
    )
    if not pr_title.strip():
        return commit_bump
    return _max_bump(_bump_for_subject(pr_title), commit_bump)


def calculate_next_version(latest_tag: str, bump_type: BumpType, override_tag: str = "") -> str:
    """Calculate the next vX.Y.Z release tag or normalize an explicit override."""
    if override_tag.strip():
        normalized = override_tag.strip()
        return normalized if normalized.startswith("v") else f"v{normalized}"

    parsed = parse_semver(latest_tag)
    if parsed is None:
        return "v1.2.4"

    major, minor, patch = parsed
    if bump_type == "major":
        return f"v{major + 1}.0.0"
    if bump_type == "minor":
        return f"v{major}.{minor + 1}.0"
    return f"v{major}.{minor}.{patch + 1}"


_PR_NOISE_HEADINGS = frozenset({
    "commits",
    "verification",
    "test plan",
    "how to test",
    "checklist",
    "notes",
    "reviewer notes",
    "screenshots",
    "full changelog",
    "summary",
})
_RELEASE_WRAPPER_HEADINGS = frozenset({
    "release notes",
    "changelog",
    "what's new",
    "whats new",
})
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^\s*```")


def _normalize_heading(text: str) -> str:
    """Strip leading emoji/punctuation and lowercase a markdown heading for matching."""
    cleaned = re.sub(r"^[^A-Za-z0-9]+", "", text).strip().lower()
    return re.sub(r"\s+", " ", cleaned)


def _is_noise_heading(level: int, normalized: str) -> bool:
    if level > 3:
        return False
    return normalized in _PR_NOISE_HEADINGS


def _is_wrapper_heading(level: int, normalized: str) -> bool:
    if level > 2:
        return False
    if normalized in _RELEASE_WRAPPER_HEADINGS:
        return True
    return normalized.startswith("what's new in ") or normalized.startswith("whats new in ")


def _extract_release_notes_from_pr_body(pr_body: str) -> str:
    """Return PR-authored release notes only when structured with `###` sections.

    Strips PR-review sections (e.g. `## Summary`, `## Verification`, `## Notes`,
    `## Test Plan`, `## Commits`) and avoids duplicating a top-level `## What's New`
    or `## Release Notes` wrapper heading. Returns an empty string when no
    release-note `###` section remains so callers fall back to commit grouping.
    """
    if not pr_body.strip():
        return ""

    kept_lines: list[str] = []
    in_fence = False
    skip_until_level: int | None = None
    has_subsection = False

    for line in pr_body.replace("\r\n", "\n").splitlines():
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            if skip_until_level is None:
                kept_lines.append(line)
            continue

        if not in_fence:
            heading_match = _HEADING_RE.match(line)
            if heading_match:
                level = len(heading_match.group(1))
                normalized = _normalize_heading(heading_match.group(2))

                if skip_until_level is not None and level <= skip_until_level:
                    skip_until_level = None

                if skip_until_level is None:
                    if _is_noise_heading(level, normalized):
                        skip_until_level = level
                        continue
                    if _is_wrapper_heading(level, normalized):
                        continue
                    if level == 3:
                        has_subsection = True

        if skip_until_level is None:
            kept_lines.append(line)

    cleaned = "\n".join(kept_lines).strip()
    if not has_subsection or len(cleaned) <= 50:
        return ""
    return cleaned


def build_release_notes(
    next_version: str,
    pr_title: str,
    pr_body: str,
    summary: CommitSummary,
) -> tuple[str, str]:
    """Build release title and markdown body from PR metadata or grouped commits."""
    clean_title_summary = clean_commit_desc(pr_title) if pr_title.strip() else "Updates and Improvements"
    release_title = f"{next_version} — {clean_title_summary}"

    body_lines = [f"## What's New in {next_version}", ""]

    pr_release_notes = _extract_release_notes_from_pr_body(pr_body)
    if pr_release_notes:
        body_lines.extend([pr_release_notes, ""])
    else:
        sections = [
            ("### 🚀 Features & Enhancements", summary.features, True),
            ("### 🐛 Bug Fixes", summary.fixes, False),
            ("### 🎨 Styling & UI Refinements", summary.styles, False),
            ("### 📖 Documentation", summary.docs, False),
            ("### ⚙️ Maintenance & Chores", summary.chores + summary.others, False),
        ]
        for heading, items, bold in sections:
            if not items:
                continue
            body_lines.append(heading)
            for sha, desc in items:
                text = clean_commit_desc(desc)
                formatted = f"**{text}**" if bold else text
                body_lines.append(f"- {formatted} (`{sha}`)")
            body_lines.append("")

    return release_title, "\n".join(body_lines).strip()


def _github_request(url: str, token: str, method: str = "GET", payload: dict | None = None) -> object:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "GitHubActions-DraftRelease",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def upsert_draft_release(
    repo: str,
    token: str,
    tag_name: str,
    target_commitish: str,
    release_title: str,
    release_body: str,
) -> dict:
    """Create or update an existing matching draft release via GitHub REST API."""
    base_url = f"https://api.github.com/repos/{repo}/releases"
    payload = {
        "tag_name": tag_name,
        "target_commitish": target_commitish,
        "name": release_title,
        "body": release_body,
        "draft": True,
        "prerelease": False,
    }

    existing_releases = _github_request(f"{base_url}?per_page=30", token, method="GET")
    existing_draft_id = None
    if isinstance(existing_releases, list):
        for release in existing_releases:
            if release.get("draft") is True and release.get("tag_name") == tag_name:
                existing_draft_id = release.get("id")
                break

    if existing_draft_id is not None:
        return _github_request(
            f"{base_url}/{existing_draft_id}",
            token,
            method="PATCH",
            payload=payload,
        )  # type: ignore[return-value]

    return _github_request(base_url, token, method="POST", payload=payload)  # type: ignore[return-value]


def main() -> int:
    repo = os.environ.get("REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    pr_title = os.environ.get("PR_TITLE", "").strip()
    pr_body = os.environ.get("PR_BODY", "").strip()
    target_commitish = os.environ.get("TARGET_COMMITISH", "main").strip() or "main"
    override_tag = os.environ.get("OVERRIDE_TAG", "").strip()

    tag_output = subprocess.run(
        ["git", "tag", "-l", "v[0-9]*.[0-9]*.[0-9]*", "--sort=-v:refname"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    tags = [t.strip() for t in tag_output.stdout.splitlines() if t.strip()]
    latest_tag = tags[0] if tags else "v1.0.0"
    print(f"Latest existing tag: {latest_tag}")

    rev_range = f"{latest_tag}..HEAD" if tags else "HEAD"
    log_output = subprocess.run(
        ["git", "log", rev_range, "--pretty=format:%h %s"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    raw_commit_lines = [line.strip() for line in log_output.stdout.splitlines() if line.strip()]
    print(f"Raw commits since {latest_tag}: {len(raw_commit_lines)}")

    summary = classify_commits(raw_commit_lines)
    bump_type = compute_bump_type(pr_title, summary)
    next_version = calculate_next_version(latest_tag, bump_type, override_tag=override_tag)

    if override_tag:
        print(f"Using manual tag override: {next_version}")
    else:
        print(f"Calculated bump ({bump_type}): {latest_tag} -> {next_version}")

    release_title, release_body = build_release_notes(
        next_version=next_version,
        pr_title=pr_title,
        pr_body=pr_body,
        summary=summary,
    )
    print("=== DRAFT RELEASE PREVIEW ===")
    print(f"Tag:   {next_version}")
    print(f"Title: {release_title}")
    print(release_body)
    print("=============================")

    try:
        resp_data = upsert_draft_release(
            repo=repo,
            token=token,
            tag_name=next_version,
            target_commitish=target_commitish,
            release_title=release_title,
            release_body=release_body,
        )
        print(f"Successfully saved draft release: {resp_data.get('html_url')}")
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")
        print(f"HTTPError {exc.code}: {err_text}")
        raise

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
