#!/usr/bin/env python3
"""Issue #359: the review compares the title to the body on every review, not by chance.

The feasibility reviewer, which reads the whole task file, answers "Does the title describe
the body?" and writes a ``**Title**:`` line; the review rules make the review agent read that
line and the assessment result's ``TITLE:`` line, and a mismatch sets ``needs_attention`` with
source ``agent`` and the word "title" in the reason (what case-029's
``expected_needs_attention_reason`` matches). The source is ``agent`` so the flag survives a
revision of the body: only a ``feasibility`` flag is ever cleared after a revision.
"""

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TYPES_ROOT = REPO_ROOT / "types"

sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))
import check_revised  # noqa: E402

# The shared prose lives with the RFE type and the Initiative family (its member inherits it).
TYPE_DIRS = ("rfe", "initiative")


def _read(type_dir, rel):
    return (TYPES_ROOT / type_dir / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("type_dir", TYPE_DIRS)
def test_feasibility_asks_and_writes_the_title_line(type_dir):
    text = _read(type_dir, "dimensions/feasibility.md")
    assert "6. **Does the title describe the body?**" in text
    assert "Answer this on every review, first pass or re-review." in text
    block = text.split("## Output", 1)[1].split("```", 2)[1]
    [title_line] = [ln for ln in block.splitlines() if ln.startswith("**Title**:")]
    assert "describes the body" in title_line
    assert 'mismatch: the title "<title>" names' in title_line
    assert "but the body describes <the work the body describes>" in title_line


@pytest.mark.parametrize("type_dir", TYPE_DIRS)
def test_review_rules_flag_a_title_mismatch(type_dir):
    text = _read(type_dir, "prompts/review-rules.md")
    [paragraph] = [
        ln
        for ln in text.splitlines()
        if ln.startswith("A title that does not describe the body: check the title on every review")
    ]
    # both inputs the review agent has in hand
    assert "the feasibility file's `**Title**:` line" in paragraph
    assert "the assessment result's `TITLE:` line" in paragraph
    # the flag, its source and the word the eval expects
    assert "`needs_attention=true` with `needs_attention_source=agent` (no dimension)" in paragraph
    assert "contains the word title" in paragraph
    # a body revision does not clear it, and a second concern does not drop it from the reason
    assert "a revision of the body does not clear this one" in paragraph
    assert "so the reason still names the title" in paragraph
    # it sits after the precedence rule it refers to and before the misfiled-item paragraph
    assert text.index("record the source that cannot be cleared automatically") < text.index(
        paragraph
    )
    assert text.index(paragraph) < text.index("A misfiled item (design §6 stage 2):")


def test_an_agent_sourced_title_flag_is_never_cleared_after_a_revision():
    # Everything else about the revision would clear a feasibility flag; source agent keeps it.
    fields = ["what", "why", "open_to_how", "not_a_task", "right_sized"]
    data = {
        "needs_attention": True,
        "needs_attention_reason": "title does not describe the body",
        "needs_attention_source": "agent",
        "needs_attention_dimension": "open_to_how",
        "auto_revised": True,
        "pass": True,
        "feasibility": "feasible",
        "scores": {"what": 2, "why": 2, "open_to_how": 2, "not_a_task": 2, "right_sized": 2},
    }
    # Positive control: the same data with a feasibility source is cleared, so the source
    # alone decides the outcome below.
    assert check_revised.feasibility_flag_addressed(
        {**data, "needs_attention_source": "feasibility"}, fields, True
    )
    assert not check_revised.feasibility_flag_addressed(data, fields, True)
