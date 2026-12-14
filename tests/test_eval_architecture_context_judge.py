#!/usr/bin/env python3
"""Tests for the ``architecture_context_used`` inline-check judge (#356).

The judge body lives inline in both ``eval.yaml`` and ``eval-initiative.yaml`` (generated from
``eval/config/skeleton.yaml``). The behavioural tests exec the body the way the harness does
(``def _check(outputs): <indented body>``) over a synthetic writer transcript: grounding counts
when the subagent that wrote the feasibility file got 200+ characters back from the docs
directory, through Read/Grep/Glob or through a Bash command that names it (#356: Opus 5.5 reads
PLATFORM.md with sed/grep where Opus 4.6 used Read).
"""

import json
import os
import textwrap

import yaml

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
EVAL_YAML = os.path.join(REPO_ROOT, "eval.yaml")
EVAL_INITIATIVE_YAML = os.path.join(REPO_ROOT, "eval-initiative.yaml")
JUDGE = "architecture_context_used"
FEASIBILITY = "artifacts/rfe-reviews/RFE-001-feasibility.md"
DOCS = ".context/architecture-context/architecture/rhoai-3.7-ea.1"
LONG = "KServe serves models through InferenceService resources. " * 6  # > 200 chars
SHORT = "rhoai-3.7-ea.1"


def _config(config_path):
    return yaml.safe_load(open(config_path))


def _check_body(config_path):
    return next(j for j in _config(config_path)["judges"] if j["name"] == JUDGE)["check"]


def _run(outputs, config_path=EVAL_YAML):
    wrapped = "def _check(outputs):\n" + textwrap.indent(_check_body(config_path), "    ")
    ns = {}
    exec(compile(wrapped, f"<check:{JUDGE}>", "exec"), ns)  # noqa: S102 - trusted repo config
    return ns["_check"](outputs=outputs)


def _event(role, block):
    return json.dumps({"type": role, "message": {"role": role, "content": [block]}})


def _transcript(*calls):
    """A writer transcript: the given (tool, input, result) calls, then the Write of the file."""
    lines = []
    for i, (tool, tool_input, result) in enumerate(calls):
        tid = f"toolu_{i}"
        lines.append(
            _event("assistant", {"type": "tool_use", "id": tid, "name": tool, "input": tool_input})
        )
        lines.append(_event("user", {"type": "tool_result", "tool_use_id": tid, "content": result}))
    lines.append(
        _event(
            "assistant",
            {
                "type": "tool_use",
                "id": "toolu_w",
                "name": "Write",
                "input": {"file_path": FEASIBILITY, "content": "x"},
            },
        )
    )
    return "\n".join(lines) + "\n"


def _outputs(tmp_path, transcript):
    case_dir = tmp_path / "cases" / "case-001"
    (case_dir / "subagents").mkdir(parents=True)
    (case_dir / "subagents" / "agent-1.jsonl").write_text(transcript, encoding="utf-8")
    return {
        "files": {FEASIBILITY: "### RFE-001\n**Feasibility**: feasible\n"},
        "case_dir": str(case_dir),
    }


def test_both_configs_count_bash_reads():
    for path in (EVAL_YAML, EVAL_INITIATIVE_YAML):
        body = _check_body(path)
        assert "def _bash_reads_docs(cmd):" in body and 'elif name == "Bash":' in body


def test_read_of_the_docs_counts(tmp_path):
    passed, msg = _run(
        _outputs(tmp_path, _transcript(("Read", {"file_path": f"{DOCS}/PLATFORM.md"}, LONG)))
    )
    assert passed is True and "1 grounded via transcript evidence" in msg


def test_bash_read_of_the_docs_counts(tmp_path):
    # Opus 5.5's shape: Read of the short version file, then sed/grep through Bash.
    passed, msg = _run(
        _outputs(
            tmp_path,
            _transcript(
                ("Read", {"file_path": ".context/architecture-context/LATEST_VERSION"}, SHORT),
                ("Bash", {"command": f"cd {DOCS} && sed -n '1,120p' PLATFORM.md"}, LONG),
                ("Bash", {"command": f"grep -n -i kserve {DOCS}/kserve.md"}, LONG),
            ),
        )
    )
    assert passed is True and "1 grounded via transcript evidence" in msg


def test_short_results_do_not_count(tmp_path):
    passed, msg = _run(
        _outputs(
            tmp_path,
            _transcript(
                ("Read", {"file_path": ".context/architecture-context/LATEST_VERSION"}, SHORT),
                ("Bash", {"command": f"ls {DOCS}"}, "PLATFORM.md kserve.md"),
            ),
        )
    )
    assert passed is False and "writer subagent never read .context/architecture-context" in msg


def test_bash_elsewhere_does_not_count(tmp_path):
    passed, msg = _run(
        _outputs(
            tmp_path,
            _transcript(
                ("Bash", {"command": "sed -n '1,200p' artifacts/rfe-tasks/RFE-001.md"}, LONG)
            ),
        )
    )
    assert passed is False and "writer subagent never read" in msg


def test_errored_bash_read_does_not_count(tmp_path):
    lines = _transcript().splitlines()
    err = [
        _event(
            "assistant",
            {
                "type": "tool_use",
                "id": "toolu_e",
                "name": "Bash",
                "input": {"command": f"cat {DOCS}/PLATFORM.md"},
            },
        ),
        json.dumps(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_e",
                            "is_error": True,
                            "content": LONG,
                        }
                    ],
                },
            }
        ),
    ]
    passed, _ = _run(_outputs(tmp_path, "\n".join(err + lines) + "\n"))
    assert passed is False


def test_listing_or_existence_check_does_not_count(tmp_path):
    long_listing = " ".join(f"component-{i}.md" for i in range(40))  # > 200 chars of filenames
    passed, _ = _run(
        _outputs(
            tmp_path,
            _transcript(
                ("Bash", {"command": f"ls -R {DOCS}"}, long_listing),
                ("Bash", {"command": f"cd {DOCS} && ls && wc -l *.md"}, long_listing),
                (
                    "Bash",
                    {"command": f"test -d {DOCS} && cat artifacts/rfe-tasks/RFE-001.md"},
                    LONG,
                ),
            ),
        )
    )
    assert passed is False


def test_path_only_in_the_description_does_not_count(tmp_path):
    passed, _ = _run(
        _outputs(
            tmp_path,
            _transcript(
                (
                    "Bash",
                    {
                        "command": "cat artifacts/rfe-tasks/RFE-001.md",
                        "description": f"Read {DOCS}",
                    },
                    LONG,
                ),
            ),
        )
    )
    assert passed is False


def test_read_after_cd_into_the_docs_counts(tmp_path):
    passed, msg = _run(
        _outputs(
            tmp_path,
            _transcript(
                ("Bash", {"command": f"cd {DOCS} && ls && sed -n '1,80p' PLATFORM.md"}, LONG)
            ),
        )
    )
    assert passed is True and "1 grounded" in msg
