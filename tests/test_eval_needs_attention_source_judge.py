#!/usr/bin/env python3
"""Tests for the ``needs_attention_source_recorded`` inline-check judge (issue #367).

The judge body is rendered into ``eval.yaml`` and ``eval-initiative.yaml`` from
``eval/config/skeleton.yaml``; the two copies differ only in the type's allowed sources. The
behavioural tests exec the body the way the harness does
(``def _check(outputs): <indented body>``) against both configs.
"""

import os
import sys
import textwrap

import pytest
import yaml

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))

import reconcile_reviews as rr  # noqa: E402

EVAL_YAML = os.path.join(REPO_ROOT, "eval.yaml")
EVAL_INITIATIVE_YAML = os.path.join(REPO_ROOT, "eval-initiative.yaml")
CONFIGS = {
    "rfe": (EVAL_YAML, "artifacts/rfe-reviews", "rfe_id", "RFE"),
    "initiative-rhaistrat": (
        EVAL_INITIATIVE_YAML,
        "artifacts/initiative-reviews",
        "initiative_id",
        "INIT",
    ),
}
JUDGE = "needs_attention_source_recorded"


def _config(config_path):
    with open(config_path) as f:
        return yaml.safe_load(f)


def _check_body(config_path):
    return next(j for j in _config(config_path)["judges"] if j["name"] == JUDGE)["check"]


def _run(type_name, *reviews):
    config_path, reviews_dir, id_field, prefix = CONFIGS[type_name]
    files = {}
    for n, fields in enumerate(reviews):
        fm = {id_field: f"{prefix}-{n:03d}", **fields}
        files[f"{reviews_dir}/{prefix}-{n:03d}-review.md"] = (
            f"---\n{yaml.safe_dump(fm)}---\n\n## Review\n"
        )
    wrapped = "def _check(outputs):\n" + textwrap.indent(_check_body(config_path), "    ")
    ns = {}
    exec(compile(wrapped, f"<check:{JUDGE}>", "exec"), ns)  # noqa: S102 - trusted repo config
    return ns["_check"](outputs={"files": files})


both_types = pytest.mark.parametrize("type_name", sorted(CONFIGS))


def test_both_configs_gate_the_judge():
    for path, *_ in CONFIGS.values():
        assert _config(path)["thresholds"][JUDGE] == {"min_pass_rate": 1.0}


def test_allowed_sources_are_the_types_own():
    rfe, init = _check_body(EVAL_YAML), _check_body(EVAL_INITIATIVE_YAML)
    assert "allowed = ['feasibility', 'rubric', 'classification', 'agent']" in rfe
    assert "allowed = ['feasibility', 'alignment', 'rubric', 'classification', 'agent']" in init


@both_types
def test_no_reviews_fails(type_name):
    config_path = CONFIGS[type_name][0]
    wrapped = "def _check(outputs):\n" + textwrap.indent(_check_body(config_path), "    ")
    ns = {}
    exec(compile(wrapped, f"<check:{JUDGE}>", "exec"), ns)  # noqa: S102
    passed, msg = ns["_check"](outputs={"files": {}})
    assert passed is False
    assert "No review files" in msg


@both_types
def test_rubric_flag_with_dimension_passes(type_name):
    passed, msg = _run(
        type_name,
        {
            "needs_attention": True,
            "needs_attention_source": "rubric",
            "needs_attention_dimension": "why",
            "needs_attention_reason": "WHY scored 0",
        },
    )
    assert passed is True, msg


@both_types
def test_flag_without_source_fails_and_names_the_file(type_name):
    passed, msg = _run(
        type_name,
        {"needs_attention": False},
        {
            "needs_attention": True,
            "error": None,
            "needs_attention_reason": "WHY scored 0: no business case",
        },
    )
    assert passed is False
    assert "-001-review.md" in msg and "without needs_attention_source" in msg
    assert "-000-review.md" not in msg


@both_types
@pytest.mark.parametrize("source", ["feasibility", "rubric"])
def test_scored_source_without_dimension_fails(type_name, source):
    passed, msg = _run(
        type_name,
        {"needs_attention": True, "needs_attention_source": source, "needs_attention_reason": "x"},
    )
    assert passed is False
    assert f"needs_attention_source={source} without needs_attention_dimension" in msg


@both_types
def test_dimension_must_be_a_score_field(type_name):
    passed, msg = _run(
        type_name,
        {
            "needs_attention": True,
            "needs_attention_source": "rubric",
            "needs_attention_dimension": "nonsense",
        },
    )
    assert passed is False
    assert "'nonsense' is not a score field" in msg


@both_types
def test_unflagged_review_without_source_passes(type_name):
    passed, msg = _run(type_name, {"needs_attention": False}, {})
    assert passed is True, msg
    assert "none flagged" in msg


@both_types
def test_source_outside_the_allowed_set_fails(type_name):
    passed, msg = _run(type_name, {"needs_attention": True, "needs_attention_source": "vibes"})
    assert passed is False
    assert "'vibes' not in" in msg


def test_alignment_is_an_initiative_source_only():
    review = {"needs_attention": True, "needs_attention_source": "alignment"}
    assert _run("initiative-rhaistrat", review)[0] is True
    passed, msg = _run("rfe", review)
    assert passed is False and "'alignment' not in" in msg


@both_types
@pytest.mark.parametrize("source", ["classification", "agent"])
def test_unscored_source_needs_no_dimension(type_name, source):
    passed, msg = _run(
        type_name,
        {
            "needs_attention": True,
            "needs_attention_source": source,
            "needs_attention_reason": "likely an RFE: one team; consider /rfe-create --type rfe",
        },
    )
    assert passed is True, msg


@both_types
def test_error_contract_flag_is_exempt(type_name):
    """verify_phase.py / pipeline_state.py / submit.py raise the flag with `error` set and no
    source (types/README.md)."""
    passed, msg = _run(
        type_name,
        {
            "needs_attention": True,
            "error": "agent_failed",
            "needs_attention_reason": "Agent failed: timeout",
        },
    )
    assert passed is True, msg
    assert "1 raised by a script" in msg


@both_types
@pytest.mark.parametrize(
    "scores, auto_revised, cycles",
    [
        ({"why": 0}, True, 2),
        ({"why": 0}, True, 1),
        ({"why": 0, "what": 0}, False, 0),
        ({}, False, 0),
    ],
)
def test_reconcile_flag_is_exempt(type_name, scores, auto_revised, cycles):
    """reconcile_reviews.py raises the cap-exhausted flag without a source; the judge
    recognises the reason it actually writes, whatever the cycles and criteria."""
    desc = rr._TYPES.get(type_name)
    full = {f: 1 for f in desc.score_fields}
    full.update(scores)
    data = {"scores": full, "score": 5, "auto_revised": auto_revised}
    reason = rr.failure_reason(data, desc, cycles)
    passed, msg = _run(
        type_name,
        {"needs_attention": True, "needs_attention_reason": reason, "pass": False},
    )
    assert passed is True, (reason, msg)


@both_types
def test_reconcile_wording_inside_agent_prose_is_not_exempt(type_name):
    passed, msg = _run(
        type_name,
        {
            "needs_attention": True,
            "needs_attention_reason": (
                "The title is wrong. Failing and not auto-revised: WHY scored 0/2."
            ),
        },
    )
    assert passed is False
    assert "without needs_attention_source" in msg
