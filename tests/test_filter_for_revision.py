#!/usr/bin/env python3
"""Tests for scripts/filter_for_revision.py — revision filtering with score regression blocking.

Covers both RFE (RHAIRFE-*, RFE-*) and Initiative (INIT-*, RHAISTRAT-*) ID routing.
"""

import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from artifact_utils import read_frontmatter, write_frontmatter  # noqa: E402

# The registered Initiative type: the sole member of the `initiative` family (AISDLC-851);
# `--type initiative` is the family alias, kept below as a CLI input.
MEMBER = "initiative-rhaistrat"

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "scripts", "filter_for_revision.py")


RFE_REVIEW_DATA = {
    "rfe_id": "RFE-001",
    "score": 5,
    "pass": False,
    "recommendation": "revise",
    "feasibility": "feasible",
    "auto_revised": False,
    "needs_attention": False,
    "scores": {
        "what": 1,
        "why": 1,
        "open_to_how": 1,
        "not_a_task": 1,
        "right_sized": 1,
    },
}

INITIATIVE_REVIEW_DATA = {
    "initiative_id": "INIT-001",
    "score": 5,
    "pass": False,
    "recommendation": "revise",
    "feasibility": "feasible",
    "auto_revised": False,
    "needs_attention": False,
    "scores": {
        "what": 1,
        "why": 1,
        "scope": 1,
        "open_to_how": 1,
        "right_sized": 1,
    },
}


def _run(args, cwd):
    result = subprocess.run(
        [sys.executable, SCRIPT] + args,
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    return result.stdout.strip(), result.stderr, result.returncode


@pytest.fixture
def workspace(tmp_path):
    for d in ["rfe-reviews", "initiative-reviews"]:
        os.makedirs(tmp_path / "artifacts" / d)
    return tmp_path


class TestRFERouting:
    def test_rfe_id_routes_to_rfe_reviews(self, workspace):
        data = {**RFE_REVIEW_DATA}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-001-review.md"), data, "rfe-review"
        )
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert "RFE-001" in out

    def test_rhairfe_id_routes_to_rfe_reviews(self, workspace):
        data = {**RFE_REVIEW_DATA, "rfe_id": "RHAIRFE-1234"}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RHAIRFE-1234-review.md"), data, "rfe-review"
        )
        out, _, rc = _run(["RHAIRFE-1234"], cwd=str(workspace))
        assert rc == 0
        assert "RHAIRFE-1234" in out


class TestInitiativeRouting:
    def test_init_id_routes_to_initiative_reviews(self, workspace):
        data = {**INITIATIVE_REVIEW_DATA}
        write_frontmatter(
            str(workspace / "artifacts/initiative-reviews/INIT-001-review.md"),
            data,
            f"{MEMBER}-review",
        )
        out, _, rc = _run(["INIT-001"], cwd=str(workspace))
        assert rc == 0
        assert "INIT-001" in out

    def test_rhoaieng_id_routes_to_initiative_reviews(self, workspace):
        data = {**INITIATIVE_REVIEW_DATA, "initiative_id": "RHAISTRAT-5000"}
        write_frontmatter(
            str(workspace / "artifacts/initiative-reviews/RHAISTRAT-5000-review.md"),
            data,
            f"{MEMBER}-review",
        )
        out, _, rc = _run(["RHAISTRAT-5000"], cwd=str(workspace))
        assert rc == 0
        assert "RHAISTRAT-5000" in out


class TestScoreRegressionBlocking:
    def test_rfe_score_regression_blocks(self, workspace):
        data = {**RFE_REVIEW_DATA, "score": 4, "before_score": 6}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-001-review.md"), data, "rfe-review"
        )
        out, stderr, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert "RFE-001" not in out
        assert "regressed" in stderr

    def test_initiative_score_regression_blocks(self, workspace):
        data = {**INITIATIVE_REVIEW_DATA, "score": 3, "before_score": 7}
        write_frontmatter(
            str(workspace / "artifacts/initiative-reviews/INIT-001-review.md"),
            data,
            f"{MEMBER}-review",
        )
        out, stderr, rc = _run(["INIT-001"], cwd=str(workspace))
        assert rc == 0
        assert "INIT-001" not in out
        assert "regressed" in stderr

    def test_reclassify_is_skipped_before_the_regression_rule(self, workspace):
        """Contrast with test_rfe_score_regression_blocks: a reclassify review whose score is
        below before_score keeps its verdict. The reclassify check runs first, so the hold is
        never rewritten to autorevise_reject (which submit.py treats as a reject: no
        needs-attention label, no comment) and the id is not emitted."""
        path = str(workspace / "artifacts/rfe-reviews/RFE-001-review.md")
        data = {**RFE_REVIEW_DATA, "recommendation": "reclassify", "score": 4, "before_score": 6}
        write_frontmatter(path, data, "rfe-review")
        out, stderr, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""
        assert "regressed" not in stderr
        fm, _ = read_frontmatter(path)
        assert fm["recommendation"] == "reclassify"


class TestFilterLogic:
    def test_passing_skipped(self, workspace):
        data = {**RFE_REVIEW_DATA, "score": 9, "pass": True, "recommendation": "submit"}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-001-review.md"), data, "rfe-review"
        )
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""

    def test_infeasible_skipped(self, workspace):
        data = {**RFE_REVIEW_DATA, "feasibility": "infeasible"}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-001-review.md"), data, "rfe-review"
        )
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""

    def test_reject_skipped(self, workspace):
        data = {**RFE_REVIEW_DATA, "recommendation": "reject"}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-001-review.md"), data, "rfe-review"
        )
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""

    def test_split_skipped(self, workspace):
        data = {**RFE_REVIEW_DATA, "recommendation": "split"}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-001-review.md"), data, "rfe-review"
        )
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""

    def test_reclassify_skipped(self, workspace):
        """A reclassify verdict (the misfiled-item rule) is held for a human whatever its pass
        says: a failing, feasible reclassify review is never routed to a revise wave."""
        data = {**RFE_REVIEW_DATA, "recommendation": "reclassify"}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-001-review.md"), data, "rfe-review"
        )
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""

    def test_initiative_reclassify_skipped(self, workspace):
        """The filter owns every revise selection for both types, split children included."""
        data = {**INITIATIVE_REVIEW_DATA, "recommendation": "reclassify"}
        write_frontmatter(
            str(workspace / "artifacts/initiative-reviews/INIT-001-review.md"),
            data,
            f"{MEMBER}-review",
        )
        out, _, rc = _run(["INIT-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""

    def test_missing_review_warns(self, workspace):
        out, stderr, rc = _run(["RFE-MISSING"], cwd=str(workspace))
        assert rc == 0
        assert out == ""
        assert "Warning" in stderr

    def test_mixed_ids_filtered(self, workspace):
        rfe_data = {**RFE_REVIEW_DATA, "rfe_id": "RFE-002"}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-002-review.md"), rfe_data, "rfe-review"
        )
        init_data = {**INITIATIVE_REVIEW_DATA, "initiative_id": "INIT-002"}
        write_frontmatter(
            str(workspace / "artifacts/initiative-reviews/INIT-002-review.md"),
            init_data,
            f"{MEMBER}-review",
        )
        passing = {**RFE_REVIEW_DATA, "rfe_id": "RFE-003", "pass": True, "score": 9}
        write_frontmatter(
            str(workspace / "artifacts/rfe-reviews/RFE-003-review.md"), passing, "rfe-review"
        )
        out, _, rc = _run(["RFE-002", "INIT-002", "RFE-003"], cwd=str(workspace))
        assert rc == 0
        assert "RFE-002" in out
        assert "INIT-002" in out
        assert "RFE-003" not in out


SINGLE_DIR = os.path.join("tmp", "rfe-assess", "single")


def _stage(workspace, item_id, text):
    """Write the copy the assess agent scored, as prep_assess stages it."""
    os.makedirs(workspace / SINGLE_DIR, exist_ok=True)
    path = workspace / SINGLE_DIR / f"{item_id}.md"
    path.write_text(text, encoding="utf-8")
    return path


SCORED_TEXT = "---\nrfe_id: RFE-001\n---\n## Problem\n\nThe text the scorer read.\n"


class TestReviewedBodyDigestStamp:
    """#366: the filter stamps reviewed_body_sha256, the digest of the staged copy the assess
    agent scored, onto every review that validated and carries no error, and fails open."""

    def _review(self, workspace, item_id="RFE-001", **overrides):
        path = str(workspace / f"artifacts/rfe-reviews/{item_id}-review.md")
        write_frontmatter(path, {**RFE_REVIEW_DATA, "rfe_id": item_id, **overrides}, "rfe-review")
        return path

    def test_stamp_is_the_digest_of_the_staged_copy(self, workspace):
        from jira_utils import body_sha256

        path = self._review(workspace)
        _stage(workspace, "RFE-001", SCORED_TEXT)
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == "RFE-001"
        fm, _ = read_frontmatter(path)
        assert fm["reviewed_body_sha256"] == body_sha256(SCORED_TEXT)

    def test_passing_review_is_stamped(self, workspace):
        from jira_utils import body_sha256

        path = self._review(workspace, **{"pass": True, "score": 9})
        _stage(workspace, "RFE-001", SCORED_TEXT)
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""
        fm, _ = read_frontmatter(path)
        assert fm["reviewed_body_sha256"] == body_sha256(SCORED_TEXT)

    def test_regressed_review_is_stamped_with_its_verdict(self, workspace, monkeypatch):
        """The digest and autorevise_reject land in one write."""
        import artifact_utils
        from jira_utils import body_sha256

        path = self._review(workspace, score=4, before_score=6)
        _stage(workspace, "RFE-001", SCORED_TEXT)
        out, stderr, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""
        assert "regressed" in stderr
        fm, _ = read_frontmatter(path)
        assert fm["recommendation"] == "autorevise_reject"
        assert fm["reviewed_body_sha256"] == body_sha256(SCORED_TEXT)

        # In process: exactly one update_frontmatter call carries both fields.
        self._review(workspace, score=4, before_score=6)
        calls = []
        real = artifact_utils.update_frontmatter

        def spy(p, updates, schema):
            calls.append(dict(updates))
            return real(p, updates, schema)

        import filter_for_revision

        monkeypatch.setattr(filter_for_revision, "update_frontmatter", spy)
        monkeypatch.chdir(workspace)
        monkeypatch.setattr(sys, "argv", ["filter_for_revision.py", "RFE-001"])
        filter_for_revision.main()
        assert calls == [
            {
                "reviewed_body_sha256": body_sha256(SCORED_TEXT),
                "recommendation": "autorevise_reject",
            }
        ]

    def test_reclassify_review_is_stamped_and_keeps_its_verdict(self, workspace):
        path = self._review(workspace, recommendation="reclassify", score=4, before_score=6)
        _stage(workspace, "RFE-001", SCORED_TEXT)
        out, stderr, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == ""
        assert "regressed" not in stderr
        fm, _ = read_frontmatter(path)
        assert fm["recommendation"] == "reclassify"
        assert "reviewed_body_sha256" in fm

    def test_error_review_is_not_stamped_and_still_emitted(self, workspace):
        path = self._review(workspace, score=0, error="assess agent stalled")
        _stage(workspace, "RFE-001", SCORED_TEXT)
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == "RFE-001"
        fm, _ = read_frontmatter(path)
        assert "reviewed_body_sha256" not in fm

    def test_missing_copy_is_not_stamped(self, workspace):
        path = self._review(workspace)
        out, stderr, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == "RFE-001"
        assert "reviewed_body_sha256 not stamped" in stderr
        fm, _ = read_frontmatter(path)
        assert "reviewed_body_sha256" not in fm

    def test_unreadable_copy_fails_open(self, workspace):
        """A directory at the copy's path fails the read: a warning, no stamp, exit 0, the
        same output."""
        path = self._review(workspace)
        os.makedirs(workspace / SINGLE_DIR / "RFE-001.md")
        out, stderr, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        assert out == "RFE-001"
        assert "reviewed_body_sha256 not stamped" in stderr
        fm, _ = read_frontmatter(path)
        assert "reviewed_body_sha256" not in fm

    def test_task_edited_after_staging_keeps_the_staged_digest(self, workspace):
        """The digest is the scored text's, never the task file's."""
        from jira_utils import body_sha256

        path = self._review(workspace)
        _stage(workspace, "RFE-001", SCORED_TEXT)
        task_dir = workspace / "artifacts" / "rfe-tasks"
        os.makedirs(task_dir)
        edited = SCORED_TEXT + "\nAn edit made after the scorer read the copy.\n"
        (task_dir / "RFE-001.md").write_text(edited, encoding="utf-8")
        _run(["RFE-001"], cwd=str(workspace))
        fm, _ = read_frontmatter(path)
        assert fm["reviewed_body_sha256"] == body_sha256(SCORED_TEXT)
        assert fm["reviewed_body_sha256"] != body_sha256(edited)

    def test_failed_write_fails_open(self, workspace):
        if os.geteuid() == 0:
            pytest.skip("root ignores file and directory modes")
        path = self._review(workspace, score=4, before_score=6)
        _stage(workspace, "RFE-001", SCORED_TEXT)
        reviews = workspace / "artifacts" / "rfe-reviews"
        os.chmod(path, 0o444)
        os.chmod(reviews, 0o555)
        try:
            out, stderr, rc = _run(["RFE-001"], cwd=str(workspace))
        finally:
            os.chmod(reviews, 0o755)
            os.chmod(path, 0o644)
        assert rc == 0
        assert out == ""
        assert "review not updated" in stderr
        assert "regressed" in stderr
        fm, _ = read_frontmatter(path)
        assert "reviewed_body_sha256" not in fm
        assert fm["recommendation"] == "revise"

    def test_restamp_overwrites_an_existing_digest(self, workspace):
        from jira_utils import body_sha256

        path = self._review(workspace, reviewed_body_sha256="0" * 64)
        _stage(workspace, "RFE-001", SCORED_TEXT)
        out, _, rc = _run(["RFE-001"], cwd=str(workspace))
        assert rc == 0
        fm, _ = read_frontmatter(path)
        assert fm["reviewed_body_sha256"] == body_sha256(SCORED_TEXT)

    def test_initiative_review_is_stamped(self, workspace):
        from jira_utils import body_sha256

        path = str(workspace / "artifacts/initiative-reviews/INIT-001-review.md")
        write_frontmatter(path, {**INITIATIVE_REVIEW_DATA}, f"{MEMBER}-review")
        text = "---\ninitiative_id: INIT-001\n---\n## Objective\n\nScored text.\n"
        _stage(workspace, "INIT-001", text)
        out, _, rc = _run(["INIT-001"], cwd=str(workspace))
        assert rc == 0
        assert out == "INIT-001"
        fm, _ = read_frontmatter(path)
        assert fm["reviewed_body_sha256"] == body_sha256(text)
