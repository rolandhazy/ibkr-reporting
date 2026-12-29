import json
from unittest.mock import MagicMock

from scripts import draft_release


def test_scoped_breaking_commit_and_pr_title_do_not_mask_commit_bumps():
    summary = draft_release.classify_commits([
        "1111111 Merge pull request #12 from user/feature",
        "2222222 feat(parser)!: switch sampling unit to underlying symbol",
        "3333333 fix: handle empty slice",
    ])
    assert summary.has_breaking is True
    assert summary.has_feature is False
    assert summary.features == [("2222222", "feat(parser)!: switch sampling unit to underlying symbol")]
    assert summary.fixes == [("3333333", "fix: handle empty slice")]

    # A generic refactor PR title must not downgrade underlying breaking/feature commits.
    assert draft_release.compute_bump_type("refactor: clean modules", summary) == "major"

    feature_only = draft_release.classify_commits(["abc1234 feat: add jitter option"])
    assert draft_release.compute_bump_type("refactor: phase 2", feature_only) == "minor"


def test_internal_ci_feat_commits_do_not_trigger_minor_bump():
    summary = draft_release.classify_commits([
        "4444444 feat: update github action draft release workflow",
        "5555555 fix: tighten regex",
    ])
    assert summary.has_feature is False
    assert draft_release.compute_bump_type("feat: tweak github workflow", summary) == "patch"


def test_calculate_next_version_and_release_notes_strip_breaking_prefix():
    assert draft_release.calculate_next_version("v1.4.2", "major") == "v2.0.0"
    assert draft_release.calculate_next_version("v1.4.2", "minor") == "v1.5.0"
    assert draft_release.calculate_next_version("v1.4.2", "patch") == "v1.4.3"
    assert draft_release.calculate_next_version("v1.4.2", "patch", override_tag="1.9.0") == "v1.9.0"

    summary = draft_release.classify_commits(["2222222 feat(parser)!: switch unit"])
    title, body = draft_release.build_release_notes(
        "v2.0.0",
        "feat(parser)!: switch unit",
        "",
        summary,
    )
    assert title == "v2.0.0 — Switch unit"
    assert "- **Switch unit** (`2222222`)" in body


def test_upsert_draft_release_patches_matching_draft_or_posts_new(monkeypatch):
    calls = []

    def fake_urlopen(req):
        calls.append({
            "url": req.full_url,
            "method": req.get_method(),
            "body": json.loads(req.data.decode("utf-8")) if req.data else None,
        })
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        if req.get_method() == "GET":
            resp.read.return_value = json.dumps([
                {"id": 99, "draft": True, "tag_name": "v1.5.0"},
                {"id": 100, "draft": False, "tag_name": "v1.4.0"},
            ]).encode("utf-8")
        else:
            resp.read.return_value = json.dumps({"html_url": "https://example.invalid/release"}).encode("utf-8")
        return resp

    monkeypatch.setattr(draft_release.urllib.request, "urlopen", fake_urlopen)

    draft_release.upsert_draft_release("owner/repo", "tok", "v1.5.0", "main", "Title", "Body")
    assert [c["method"] for c in calls] == ["GET", "PATCH"]
    assert calls[1]["url"].endswith("/releases/99")
    assert calls[1]["body"]["target_commitish"] == "main"

    calls.clear()
    draft_release.upsert_draft_release("owner/repo", "tok", "v1.6.0", "main", "Title 2", "Body 2")
    assert [c["method"] for c in calls] == ["GET", "POST"]
    assert calls[1]["url"].endswith("/releases")


def test_build_release_notes_falls_back_on_pr_review_body_without_subsections():
    pr_body = """## Summary
- **Sampling (`0e865d1`):** Added whole-underlying sampling and jitter.

## Verification
- `.venv/bin/pytest -v -m "not browser"` -> 42 passed

## Notes
- Adjust the PR title before merging.
"""
    summary = draft_release.classify_commits([
        "0e865d1 feat: add underlying sampling and PnL jitter",
        "fbd94df ci: upgrade GitHub Actions to Node 24",
    ])
    _, body = draft_release.build_release_notes("v1.4.0", "feat: sampling", pr_body, summary)
    assert "## Summary" not in body
    assert "## Verification" not in body
    assert "## Notes" not in body
    assert "### 🚀 Features & Enhancements" in body
    assert "- **Add underlying sampling and PnL jitter** (`0e865d1`)" in body
    assert "### ⚙️ Maintenance & Chores" in body
    assert "- Upgrade GitHub Actions to Node 24 (`fbd94df`)" in body


def test_build_release_notes_keeps_release_subsections_and_strips_noise_sections():
    pr_body = """## What's New in v1.4.0

### ⚙️ Changes
- **Remove `1d` time slice**: Drop `1d` from defaults and CLI config.

### 🧪 Testing & Docs
- Add slice tests and update README docs for the current supported range.

## Verification
- `pytest` passed locally.

## Commits
- abc1234 something internal
"""
    summary = draft_release.classify_commits(["abc1234 chore: fallback"])
    _, body = draft_release.build_release_notes("v1.4.0", "feat: cleanup", pr_body, summary)
    assert body.count("## What's New in v1.4.0") == 1
    assert "### ⚙️ Changes" in body
    assert "### 🧪 Testing & Docs" in body
    assert "## Verification" not in body
    assert "## Commits" not in body
    assert "abc1234" not in body


def test_build_release_notes_ignores_headings_inside_code_fences():
    pr_body = """## Summary
- Some PR description that is definitely longer than fifty characters overall.

```markdown
### Fake Heading Inside Code Block
- not a real release section
```
"""
    summary = draft_release.classify_commits(["1234567 fix: tighten parser"])
    _, body = draft_release.build_release_notes("v1.4.1", "fix: parser", pr_body, summary)
    assert "Fake Heading Inside Code Block" not in body
    assert "### 🐛 Bug Fixes" in body
    assert "- Tighten parser (`1234567`)" in body
