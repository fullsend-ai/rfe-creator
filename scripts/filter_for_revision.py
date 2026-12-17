#!/usr/bin/env python3
"""Filter IDs to those needing revision, rejecting score regressions.

Supports both RFE IDs (RHAIRFE-*, RFE-*) and Initiative IDs (RHAISTRAT-*, INIT-*).

For each ID:
- If recommendation=reclassify: skip (held for a human; checked first so the regression
  rule never rewrites the verdict to autorevise_reject)
- If score < before_score: sets recommendation=autorevise_reject (revision made it worse)
- If pass=true: skip (already passing)
- If feasibility=infeasible: skip (can't be fixed by revision)
- If recommendation=reject, autorevise_reject or split: skip
- Otherwise: include in output for revision

Before those rules, every ID whose review validated and carries no ``error`` is stamped with
``reviewed_body_sha256`` (#366): the digest (jira_utils.body_sha256) of the copy the assess
agent scored, ``<prep_assess.SINGLE_DIR>/<ID>.md``, never of the task file. submit.py's
interrupted-revision hold publishes a changed body under a hold switch only when it is that
text (pipeline correctness reference §5.12). Both orchestrators run this script after each
review wave that has a filter seam, before the revise baseline records the review mtime, so
the stamp lands first. It is one write per ID, in the same write as a regression's
``autorevise_reject``, and it fails open: a missing copy or a failed write is a stderr line,
the ID keeps its place in the output and the exit code stays 0.

Usage:
    python3 scripts/filter_for_revision.py ID1 [ID2 ...]

Output:
    Space-separated IDs that should receive a revise agent, or empty if none.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import type_registry
from artifact_utils import read_frontmatter_validated, update_frontmatter
from jira_utils import body_sha256
from prep_assess import SINGLE_DIR

_TYPES = type_registry.load()


def _review_path_and_schema(item_id):
    """Review path and schema of the type that owns ``item_id``; anything unrecognised is an
    rfe (the default branch of the prefix sniff this replaces)."""
    desc = _TYPES.detect(item_id) or _TYPES.get("rfe")
    return f"{desc.dirs()['reviews']}/{item_id}-review.md", f"{desc.name}-review"


def _scored_digest(item_id):
    """The digest of the copy the assess agent scored, or None (with a stderr line) when the
    copy is missing or unreadable: no copy means no stamp, never a digest of the task file."""
    path = os.path.join(SINGLE_DIR, f"{item_id}.md")
    try:
        with open(path, encoding="utf-8") as f:
            return body_sha256(f.read())
    except (OSError, UnicodeDecodeError) as e:
        print(
            f"Warning: {item_id}: reviewed_body_sha256 not stamped, cannot read {path}: {e}",
            file=sys.stderr,
        )
        return None


def main():
    if len(sys.argv) < 2:
        print("Usage: filter_for_revision.py ID1 [ID2 ...]", file=sys.stderr)
        sys.exit(1)

    ids = sys.argv[1:]
    revise_ids = []

    for rfe_id in ids:
        review_path, schema = _review_path_and_schema(rfe_id)
        try:
            data, _ = read_frontmatter_validated(review_path, schema)
        except Exception as e:
            print(f"Warning: cannot read review for {rfe_id}: {e}", file=sys.stderr)
            continue

        score = data.get("score", 0)
        before_score = data.get("before_score")
        passed = data.get("pass", False)
        feasibility = data.get("feasibility", "feasible")
        recommendation = data.get("recommendation", "revise")

        # Decide the regression verdict first, so one write carries it with the stamp.
        regressed = (
            recommendation != "reclassify" and before_score is not None and score < before_score
        )
        updates = {}
        # #366: stamp the digest of the text this review scored. Never on an error stub
        # (score=0 with an error): a stamped stub would let submit publish unreviewed text.
        if not data.get("error"):
            digest = _scored_digest(rfe_id)
            if digest is not None:
                updates["reviewed_body_sha256"] = digest
        if regressed:
            updates["recommendation"] = "autorevise_reject"
        if updates:
            try:
                update_frontmatter(review_path, updates, schema)
            except Exception as e:
                # Fail open: the id keeps its place and the exit code stays 0 (a non-zero exit
                # aborts the dispatcher's whole run).
                print(
                    f"Warning: {rfe_id}: review not updated ({', '.join(updates)}): {e}",
                    file=sys.stderr,
                )

        # Held for a human (the review's misfiled-item rule): never revised, and excluded from
        # the regression verdict above so it is never rewritten to autorevise_reject
        # (submit.py would then treat the item as a reject: no label, no comment).
        if recommendation == "reclassify":
            continue

        # Check for score regression (the verdict was written above)
        if regressed:
            print(
                f"{rfe_id}: score regressed ({before_score} -> {score}), setting autorevise_reject",
                file=sys.stderr,
            )
            continue

        if passed:
            continue

        if feasibility == "infeasible":
            continue

        if recommendation in ("reject", "autorevise_reject", "split", "reclassify"):
            continue

        revise_ids.append(rfe_id)

    print(" ".join(revise_ids))


if __name__ == "__main__":
    main()
