#!/usr/bin/env python3
"""Tests for the ``first_review_expectation`` inline-check judge, and the shape of the LLM
judges it ships with (the content-only quality judge, ``evidence_fidelity`` and
``self_score_calibration``).

The check body lives inline in both ``eval.yaml`` and ``eval-initiative.yaml`` (generated from
``eval/config/skeleton.yaml``); the behavioural tests exec it the way the harness does
(``def _check(outputs): <indented body>``).
"""

import ast
import glob
import os
import re
import sys
import textwrap

import pytest
import yaml

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))
import type_registry  # noqa: E402

REG = type_registry.load(extra_roots=[], env={})
# config key -> registered descriptor (initiative is the family's sole member)
DESCS = {"rfe": REG.get("rfe"), "initiative": REG.get("initiative-rhaistrat")}
DATASETS = {
    "rfe": os.path.join(REPO_ROOT, "eval", "dataset", "cases"),
    "initiative": os.path.join(REPO_ROOT, "eval", "initiative-dataset", "cases"),
}
EVAL_YAML = os.path.join(REPO_ROOT, "eval.yaml")
EVAL_INITIATIVE_YAML = os.path.join(REPO_ROOT, "eval-initiative.yaml")
CONFIGS = {
    "rfe": (EVAL_YAML, "rfe_quality", "artifacts/rfe-reviews", "artifacts/rfe-tasks", "RFE"),
    "initiative": (
        EVAL_INITIATIVE_YAML,
        "initiative_quality",
        "artifacts/initiative-reviews",
        "artifacts/initiatives",
        "INIT",
    ),
}
JUDGE = "first_review_expectation"
PASSING = {"what": 2, "why": 2, "open_to_how": 2, "not_a_task": 2, "right_sized": 2}


def _config(config_path):
    return yaml.safe_load(open(config_path))


def _judge(config_path, name):
    return next(j for j in _config(config_path)["judges"] if j["name"] == name)


def _run(outputs, typ="rfe"):
    body = _judge(CONFIGS[typ][0], JUDGE)["check"]
    wrapped = "def _check(outputs):\n" + textwrap.indent(body, "    ")
    ns = {}
    exec(compile(wrapped, f"<check:{JUDGE}>", "exec"), ns)  # noqa: S102 - trusted repo config
    return ns["_check"](outputs=outputs)


def _outputs(annotations, typ="rfe", n_tasks=1, split_status=False, **fm):
    # split_status only adds the split step's status file: the check must not read it
    _, _, reviews, tasks, prefix = CONFIGS[typ]
    files = {f"{reviews}/{prefix}-001-review.md": f"---\n{yaml.safe_dump(fm)}---\n\n## Review\n"}
    for i in range(n_tasks):
        files[f"{tasks}/{prefix}-00{i + 1}.md"] = "---\ntitle: t\n---\nbody\n"
    files[f"{tasks}/{prefix}-001-removed-context.md"] = "companion, not an item"
    if split_status:
        files[f"{reviews}/{prefix}-001-split-status.yaml"] = "action: no-split\n"
    return {"files": files, "annotations": annotations}


# ---- first_review_expectation --------------------------------------------------------------


def test_both_configs_identical_apart_from_dirs_and_criteria():
    def norm(body):
        for typed in ("rfe-reviews", "initiative-reviews", "rfe-tasks", "initiatives"):
            body = body.replace(typed, "<dir>")
        return re.sub(r"criteria = \[[^\]]*\]", "criteria = <fields>", body)

    assert norm(_judge(EVAL_YAML, JUDGE)["check"]) == norm(
        _judge(EVAL_INITIATIVE_YAML, JUDGE)["check"]
    )


def test_no_label_is_not_checked():
    passed, msg = _run(_outputs({}, before_scores=PASSING))
    # the phrase the description and README tell a reader to grep judges.json for
    assert passed is True and msg.startswith("not checked: no first-review label")


def test_expected_scores_compare_exactly():
    ann = {"expected_scores": {"why": 0, "what": None}}
    passed, msg = _run(_outputs(ann, before_scores={**PASSING, "why": 0}, scores=PASSING))
    assert passed is True and "why: first review 0" in msg
    passed, msg = _run(_outputs(ann, before_scores=PASSING))
    assert passed is False and "why: first review 2, expected 0" in msg


def test_score_tolerance_is_not_used():
    # on a 0-2 scale a tolerance of 1 fails only an opposite extreme: the softened 1 a weak
    # draft earns must fail an expected 0, whatever score_tolerance the case carries
    for tolerance in (None, 1):
        ann = {"expected_scores": {"why": 0}, "score_tolerance": tolerance}
        passed, msg = _run(_outputs(ann, before_scores={**PASSING, "why": 1}))
        assert passed is False and "why: first review 1, expected 0" in msg


def test_falls_back_to_scores_on_an_unrevised_review():
    ann = {"expected_scores": {"right_sized": 2}}
    assert _run(_outputs(ann, scores=PASSING, auto_revised=False))[0] is True


@pytest.mark.parametrize(
    "fm",
    [
        {"auto_revised": True, "scores": PASSING},
        {"auto_revised": False, "before_score": 6, "score": 9, "scores": PASSING},
    ],
)
def test_revised_review_without_before_scores_fails(fm):
    passed, msg = _run(_outputs({"expected_scores": {"why": 0}}, **fm))
    assert passed is False and "first-review scores not recorded" in msg


def test_expected_pass_uses_the_first_review():
    ann = {"expected_pass": False}
    # failed first review (a zero), passed after revision: the label is about the first review
    assert _run(_outputs(ann, before_scores={**PASSING, "why": 0}, scores=PASSING))[0] is True
    passed, msg = _run(_outputs(ann, before_scores=PASSING))
    assert passed is False and "pass: first review True, expected False" in msg


@pytest.mark.parametrize(
    "rec, fm, ok",
    [
        ("split", {"recommendation": "split"}, True),
        # split_collect.py rewrote a no-split (or childless) split to revise after recording
        # the first review's verdict: the label is about the first review
        ("split", {"recommendation": "revise", "before_recommendation": "split"}, True),
        # ... and a rewrite with nothing recorded is not a first-review split
        ("split", {"recommendation": "revise"}, False),
        ("split", {"recommendation": "submit", "auto_revised": False}, False),
        # a first-review split that was rewritten to revise is not a first-review revise
        ("revise", {"recommendation": "revise", "before_recommendation": "split"}, False),
        ("revise", {"recommendation": "submit", "auto_revised": True}, True),
        ("revise", {"recommendation": "submit", "auto_revised": False}, False),
        ("reject", {"recommendation": "reject"}, True),
        # autorevise_reject is written after a regressed RE-review: the first said revise
        ("reject", {"recommendation": "autorevise_reject", "auto_revised": True}, False),
        ("reject", {"recommendation": "reject", "auto_revised": True}, False),
        ("submit", {"recommendation": "submit", "auto_revised": True}, False),
        ("submit", {"recommendation": "submit", "auto_revised": False}, True),
        ("reclassify", {"recommendation": "reclassify"}, True),
        ("reclassify", {"recommendation": "submit", "auto_revised": False}, False),
        ("reclassify", {"recommendation": "revise", "auto_revised": True}, False),
        # a verdict a RE-review reached is not the first review's: split_collect.py records
        # nothing on a revised item, so a revised item's final split or reclassify fails
        ("split", {"recommendation": "split", "auto_revised": True}, False),
        ("reclassify", {"recommendation": "reclassify", "auto_revised": True}, False),
        # ... while a verdict recorded before the rewrite still counts after a revision
        (
            "split",
            {"recommendation": "revise", "before_recommendation": "split", "auto_revised": True},
            True,
        ),
    ],
)
def test_expected_recommendation(rec, fm, ok):
    passed, msg = _run(_outputs({"expected_recommendation": rec}, **fm))
    assert passed is ok, msg


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_split_is_read_from_before_recommendation_in_batch_mode(typ):
    # batch mode: split children get ids after the batch and reach no case, so the case holds
    # only the parent review (rewritten to revise) and its single task file; the preserved
    # verdict alone decides, with no task-file count or child ordering involved
    ann = {"expected_recommendation": "split"}
    out = _outputs(ann, typ=typ, recommendation="revise", before_recommendation="split")
    passed, msg = _run(out, typ=typ)
    assert passed is True and "first review split, final revise" in msg, msg


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_task_file_count_and_status_file_are_not_split_evidence(typ):
    ann = {"expected_recommendation": "split"}
    out = _outputs(ann, typ=typ, n_tasks=3, split_status=True, recommendation="submit")
    passed, msg = _run(out, typ=typ)
    assert passed is False and "first review submit" in msg, msg


def test_unknown_recommendation_label_fails_loudly():
    passed, msg = _run(_outputs({"expected_recommendation": "approve"}, recommendation="submit"))
    assert passed is False and "unknown expected_recommendation 'approve'" in msg


def test_revision_expected_labels_are_left_to_revision_coverage():
    ann = {
        "expected_pass": False,
        "expected_recommendation": "revise",
        "tags": ["revision-expected"],
    }
    passed, msg = _run(_outputs(ann, before_scores=PASSING, recommendation="submit"))
    assert passed is True and "no first-review label" in msg
    # ... but a targeted expected_score on the same case is still tested
    ann["expected_scores"] = {"why": 0}
    assert _run(_outputs(ann, before_scores=PASSING))[0] is False


def test_the_reviewed_item_is_the_lowest_id():
    out = _outputs({"expected_scores": {"why": 0}}, before_scores={**PASSING, "why": 0})
    out["files"]["artifacts/rfe-reviews/RFE-002-review.md"] = (
        "---\n" + yaml.safe_dump({"before_scores": PASSING}) + "---\n"
    )
    passed, msg = _run(out)
    assert passed is True and msg.startswith("RFE-001-review.md")


def test_no_review_fails():
    passed, msg = _run({"files": {}, "annotations": {"expected_pass": True}})
    assert passed is False and "No review files" in msg


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_reclassify_label_on_both_types(typ):
    # the misfiled cases (rfe case-027, initiative case-022) carry no revision-expected tag
    ann = {"expected_recommendation": "reclassify"}
    passed, msg = _run(_outputs(ann, typ=typ, recommendation="reclassify"), typ=typ)
    assert passed is True, msg
    passed, msg = _run(_outputs(ann, typ=typ, recommendation="submit"), typ=typ)
    assert passed is False and "expected reclassify" in msg


def test_initiative_config():
    ann = {"expected_scores": {"right_sized": 0}, "expected_recommendation": "split"}
    scores = {"what": 2, "why": 2, "scope": 2, "open_to_how": 2, "right_sized": 2}
    passed, msg = _run(
        _outputs(ann, typ="initiative", before_scores=scores, recommendation="submit"),
        typ="initiative",
    )
    assert passed is False
    assert "right_sized: first review 2, expected 0" in msg and "expected split" in msg


# ---- the shipped labels -------------------------------------------------------------------


def _shipped_cases():
    for typ, root in sorted(DATASETS.items()):
        for case in sorted(glob.glob(os.path.join(root, "case-*"))):
            ann = yaml.safe_load(open(os.path.join(case, "annotations.yaml"))) or {}
            yield pytest.param(typ, ann, id=f"{typ}-{os.path.basename(case)[:8]}")


def _correct_first_review(typ, ann, split_rewritten=False):
    """The minimal first review a correct pipeline writes for these labels. With
    split_rewritten, a first-review split that the split step rewrote to revise after
    recording the verdict (batch mode: the children reach no case)."""
    fields = list(DESCS[typ].score_fields)
    before = {f: 2 for f in fields}
    before.update({k: v for k, v in (ann.get("expected_scores") or {}).items() if v is not None})
    if ann.get("expected_pass") is False and all(v != 0 for v in before.values()):
        before[fields[0]] = 0
    rec = ann.get("expected_recommendation") or "submit"
    fm = {"before_scores": before, "recommendation": rec, "auto_revised": rec == "revise"}
    if rec == "revise":
        fm["scores"] = {f: 2 for f in fields}
    if rec == "split" and split_rewritten:
        fm.update(recommendation="revise", before_recommendation="split")
    return _outputs(ann, typ=typ, **fm)


@pytest.mark.parametrize("split_rewritten", [False, True], ids=["as-reviewed", "split-rewritten"])
@pytest.mark.parametrize("typ, ann", list(_shipped_cases()))
def test_shipped_labels_pass_a_correct_first_review(typ, ann, split_rewritten):
    passed, msg = _run(_correct_first_review(typ, ann, split_rewritten), typ=typ)
    assert passed is True, msg


@pytest.mark.parametrize("typ, ann", list(_shipped_cases()))
def test_shipped_labels_are_well_formed(typ, ann):
    fields = set(DESCS[typ].score_fields)
    labelled = {k for k, v in (ann.get("expected_scores") or {}).items() if v is not None}
    assert labelled <= fields, labelled - fields
    rec = ann.get("expected_recommendation")
    assert rec in (None, "submit", "revise", "split", "reject", "reclassify"), rec


def test_case_012_no_longer_expects_revise():
    # since #188 forwarded the requester context, the sparse case drafts at 7 and is not revised
    (case,) = glob.glob(os.path.join(DATASETS["initiative"], "case-012-*"))
    ann = yaml.safe_load(open(os.path.join(case, "annotations.yaml")))
    assert ann["expected_recommendation"] is None


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_check_criteria_list_is_the_descriptors(typ):
    body = _judge(CONFIGS[typ][0], JUDGE)["check"]
    assert f"criteria = {list(DESCS[typ].score_fields)!r}" in body


# ---- the LLM judges ------------------------------------------------------------------------

FILTERED = "{% for path, text in outputs.files.items() if (path.startswith("


def _filtered_loop(prompt):
    start = prompt.index("{% for path, text in outputs.files.items()")
    return prompt[start : prompt.index("{% endfor %}", start) + len("{% endfor %}")]


@pytest.mark.parametrize("judge_name", ["quality", "evidence_fidelity"])
@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_content_judges_render_the_task_files_and_feasibility_notes_only(typ, judge_name):
    jinja2 = pytest.importorskip("jinja2")
    path, quality, reviews, tasks, prefix = CONFIGS[typ]
    prompt = _judge(path, quality if judge_name == "quality" else judge_name)["prompt"]
    files = {
        f"{tasks}/{prefix}-001.md": "TASK-BODY",
        # companions a revision or a Jira-sourced batch leaves next to the task file
        f"{tasks}/{prefix}-001-removed-context.md": "REMOVED-MD",
        f"{tasks}/{prefix}-001-removed-context.yaml": "REMOVED-YAML",
        f"{tasks}/{prefix}-001-comments.md": "COMMENTS",
        f"{reviews}/{prefix}-001-review.md": "REVIEW-TABLE",
        f"{reviews}/{prefix}-001-feasibility.md": "FEASIBILITY",
    }
    rendered = jinja2.Template(_filtered_loop(prompt)).render(outputs={"files": files})
    assert "TASK-BODY" in rendered and "FEASIBILITY" in rendered
    for leaked in ("REMOVED-MD", "REMOVED-YAML", "COMMENTS", "REVIEW-TABLE"):
        assert leaked not in rendered, leaked


def _labels(typ):
    labels = DESCS[typ].get("reporting.criterion_labels")
    return ", ".join(labels[f] for f in DESCS[typ].score_fields)


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_quality_judge_is_content_only_and_sees_the_input(typ):
    path, quality, _, tasks, _ = CONFIGS[typ]
    j = _judge(path, quality)
    n = len(DESCS[typ].score_fields)
    assert j["score_range"] == [0, 2 * n] and j["samples"] == 3
    prompt = j["prompt"]
    assert "{{ inputs }}" in prompt
    # only the task files and the item's feasibility notes: never the review's score table
    assert "{{ outputs }}" not in prompt and FILTERED in prompt
    assert f"path.startswith('{tasks}/')" in prompt and "-feasibility.md" in prompt
    assert re.search(r"Do NOT lower WHY only because the request\s+itself has no", prompt)
    assert "calibrat" not in prompt.lower()
    assert "verdicts" not in prompt.split("**Quality criteria**")[1]
    # one source rule for the feasibility notes, and a hedged example is still evidence
    assert "Ignore the pipeline's own review scores, verdicts and" not in prompt
    assert "states evidence the request does not contain" in prompt
    assert "technical fact that neither the request nor the" in " ".join(prompt.split())
    assert "illustrative or hedged example" in prompt
    assert "Archived" in prompt
    assert _labels(typ) in " ".join(prompt.split())
    # provisional: no min_mean until a baseline with the configured judge model
    assert quality not in _config(path)["thresholds"]


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_fidelity_and_calibration_judges(typ):
    path = CONFIGS[typ][0]
    fid = _judge(path, "evidence_fidelity")
    assert fid["feedback_type"] == "bool" and "samples" not in fid
    assert "{{ inputs }}" in fid["prompt"]
    assert "{{ outputs }}" not in fid["prompt"] and FILTERED in fid["prompt"]
    # business facts must trace to the request: notes source technical facts only, and only
    # the material shown counts
    assert "TECHNICAL fact only" in fid["prompt"]
    assert "must come from the request itself" in fid["prompt"]
    assert "if you cannot find the fact there, it is" in fid["prompt"]
    assert "IS a claim" in fid["prompt"]
    sources = fid["prompt"].split("decide where it comes from:")[1].split("A named customer")[0]
    assert "another work item" not in sources and "sibling" not in fid["prompt"]
    cal = _judge(path, "self_score_calibration")
    n = len(DESCS[typ].score_fields)
    assert cal["score_range"] == [0, n] and "{{ inputs }}" in cal["prompt"]
    # warranted follows the pipeline's own rubric: an honest no-evidence item is WHY 0 there
    assert "as the pipeline's assess rubric does" in cal["prompt"]
    assert "warranted WHY 0 here" in cal["prompt"]
    assert "is not penalized for that" not in cal["prompt"]
    # each item is compared with its own review, and an all-Archived listing has a target
    flat = " ".join(cal["prompt"].split())
    assert "that item's own review" in flat and "never another item's" in flat
    assert "when every task file shown is Archived" in flat
    if typ == "rfe":
        # the assess rubric's Y=1: a generic segment without named accounts is not a 0
        assert "a generic segment or competitive gap without named accounts is 1" in flat
    assert "samples" not in _judge(path, "revision_quality")
    thresholds = _config(path)["thresholds"]
    # no gate yet: provisional until a baseline is scored with them
    for name in ("evidence_fidelity", "self_score_calibration", JUDGE):
        assert name not in thresholds


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_reward_gates_on_the_structural_checks_only(typ):
    path, quality, *_ = CONFIGS[typ]
    reward = _config(path)["reward"]
    assert reward["gate"] is False
    formula = reward["formula"]
    assert f"gate * (0.75 * {quality} + 0.25 * revision_quality)" in formula
    for name in ("evidence_fidelity", JUDGE, "self_score_calibration", "classification_signal"):
        assert name not in formula
    names = {j["name"] for j in _config(path)["judges"]}
    gated = re.search(r"min\(\[([^\]]*)\]\)", formula).group(1)
    for name in (g.strip() for g in gated.split(",")):
        assert name in names and _config(path)["thresholds"][name] == {"min_pass_rate": 1.0}


# agent_eval.harbor.reward._SAFE_FUNCS
_REWARD_FUNCS = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "sum": sum,
    "len": len,
    "mean": lambda xs: sum(xs) / len(xs) if xs else 0.0,
}


def _harbor_reward(path, per_judge):
    """The reward agent_eval.harbor.reward.compute_reward_from_config gives an expression
    formula with gate false, re-implemented so CI needs no harness install (checked against
    harness 1.70.0 and 1.72.0). Mirrored: a judge with a bool value is 1.0/0.0; a numeric one
    is normalized over its own score_range, else the reward's score_range, else [1, 5]
    (_resolve_range); a judge with no value or a non-numeric one is left undefined; the
    formula's statements are split by the AST, the last one is the reward, the harness's
    function set is available, any exception scores 0.0, and the result is clamped to [0, 1].
    Not mirrored (no shipped formula reaches them): the harness's AST allow-list of node
    types, its `raw` judges, and the `weighted` and single-`judge` modes."""
    cfg = _config(path)
    reward_cfg = cfg["reward"]
    fallback = reward_cfg.get("score_range") or [1, 5]
    ranges = {j["name"]: j["score_range"] for j in cfg["judges"] if j.get("score_range")}
    env = {}
    for name, value in per_judge.items():
        if isinstance(value, bool):
            env[name] = 1.0 if value else 0.0
        elif isinstance(value, (int, float)):
            lo, hi = ranges.get(name, fallback)
            env[name] = max(0.0, min(1.0, (value - lo) / (hi - lo))) if hi != lo else 0.0
    env.update(_REWARD_FUNCS)
    tree = ast.parse(reward_cfg["formula"].strip())
    *setup, last = tree.body
    try:
        if setup:
            module = ast.Module(body=setup, type_ignores=[])
            exec(compile(module, "<reward>", "exec"), {"__builtins__": {}}, env)  # noqa: S102
        expr = ast.Expression(body=last.value)
        value = eval(compile(expr, "<reward>", "eval"), {"__builtins__": {}}, env)  # noqa: S307
        return max(0.0, min(1.0, float(value)))
    except Exception:  # the harness warns on stderr and scores 0.0
        return 0.0


def _norm(path, name, value):
    lo, hi = next(j["score_range"] for j in _config(path)["judges"] if j["name"] == name)
    return (value - lo) / (hi - lo)


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_reward_behaviour(typ):
    path, quality, *_ = CONFIGS[typ]
    judges = [j["name"] for j in _config(path)["judges"] if j["name"] != "pairwise"]
    base = {n: True for n in judges}
    base.update({quality: 8, "revision_quality": 5, "self_score_calibration": 5})

    def reward(**overrides):
        return round(_harbor_reward(path, {**base, **overrides}), 4)

    def expect(q, rev):
        return round(
            0.75 * _norm(path, quality, q) + 0.25 * _norm(path, "revision_quality", rev), 4
        )

    assert reward() == expect(8, 5) == 0.85
    # the provisional judges never move it, whether they fail, score 0 or error
    assert (
        reward(evidence_fidelity=False, first_review_expectation=False, self_score_calibration=0)
        == 0.85
    )
    assert (
        reward(evidence_fidelity=None, first_review_expectation=None, self_score_calibration=None)
        == 0.85
    )
    # neither do the thresholded checks outside the gate
    assert (
        reward(
            revision_coverage=False, classification_signal=False, architecture_context_used=False
        )
        == 0.85
    )
    # the quality judge (no min_mean yet) drives it ...
    assert reward(**{quality: 2}) == expect(2, 5) == 0.4
    assert reward(**{quality: 0}) == expect(0, 5) == 0.25
    # ... and an unscored quality (every sample errored) is an unscored trial
    assert reward(**{quality: None}) == 0.0
    assert reward(revision_quality=None) == 0.0
    # a structural gate that fails or errors zeros it
    assert reward(pipeline_flow=False) == 0.0
    assert reward(files_exist=None) == 0.0


OVERRIDES = {
    "rfe": os.path.join(REPO_ROOT, "eval", "optimize", "rfe-equal-weight.yaml"),
    "initiative": os.path.join(REPO_ROOT, "eval", "optimize", "initiative-equal-weight.yaml"),
}


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_optimize_override_is_cap_evolves_own_composition(typ):
    # eval/README.md "Optimization (cap-evolve)": the explicit opt-out restores the reward
    # cap-evolve's intake synthesizes for a config without one (propose_reward: every judge
    # but pairwise at 1.0, gate false), over the unchanged base config
    base_path = CONFIGS[typ][0]
    raw = _config(OVERRIDES[typ])
    extends = os.path.join(os.path.dirname(OVERRIDES[typ]), raw["extends"])
    assert os.path.normpath(extends) == os.path.normpath(base_path)
    assert set(raw) == {"extends", "reward"}, "the override replaces reward: and nothing else"
    judges = [j["name"] for j in _config(base_path)["judges"] if j["name"] != "pairwise"]
    assert raw["reward"] == {
        "formula": "weighted",
        "gate": False,
        "weights": {name: 1.0 for name in judges},
    }
    assert list(raw["reward"]["weights"]) == judges, "same order as the base's judges"


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_optimize_override_is_opt_in_only(typ):
    # the generated configs keep the gated block; nothing extends the override implicitly
    base = _config(CONFIGS[typ][0])
    assert "gate = min([" in base["reward"]["formula"]
    for profile in glob.glob(os.path.join(REPO_ROOT, "eval-profiles", "*.yaml")):
        assert "eval/optimize" not in open(profile).read(), profile


@pytest.mark.parametrize("typ", sorted(CONFIGS))
def test_score_from_rationale_patterns_are_line_anchored(typ):
    # agent-eval-harness #357 compiles the pattern MULTILINE and applies it only when every
    # match agrees; anchoring to the line the prompt asks for keeps a total the rationale
    # quotes from the artifact mid-sentence from matching at all
    path, quality, *_ = CONFIGS[typ]
    n = len(DESCS[typ].score_fields)
    q = re.compile(_judge(path, quality)["score_from_rationale"], re.MULTILINE)
    cal = re.compile(_judge(path, "self_score_calibration")["score_from_rationale"], re.MULTILINE)
    assert q.pattern.startswith("^TOTAL:") and cal.pattern.startswith("^MATCHES:")
    rationale = f"WHAT: 2\nThe draft calls itself TOTAL: {2 * n}/{2 * n}.\nTOTAL: 7/{2 * n}\nmore"
    assert q.findall(rationale) == ["7"]
    assert cal.findall(f"x: pipeline 2, warranted 2; MATCHES: 5/{n} claimed\nMATCHES: 3/{n}") == [
        "3"
    ]


def test_initiative_verdict_checks_moved_to_calibration():
    q = _judge(EVAL_INITIATIVE_YAML, "initiative_quality")["prompt"]
    cal = _judge(EVAL_INITIATIVE_YAML, "self_score_calibration")["prompt"]
    assert "feasibility and alignment verdicts" not in q
    assert "feasibility and alignment verdicts" in cal
