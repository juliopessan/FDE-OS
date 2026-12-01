"""The pull-request workflow.

GitHub Actions cannot run here, so these cases hold the shape of
.github/workflows/ci.yml: what triggers it, that each check runs the command
that can fail the job, that installs use the lockfiles, and that no secret is
involved. They read the file as text on purpose — the engine has no YAML
dependency and a check on the workflow should not add one.
"""

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def _job(name: str) -> str:
    """The text of one top-level job, up to the next job."""
    match = re.search(rf"^  {name}:\n(.*?)(?=^  [\w-]+:\n|\Z)", WORKFLOW, re.S | re.M)
    assert match, f"job {name!r} is missing from ci.yml"
    return match.group(1)


def test_runs_on_pull_requests_to_main():
    assert re.search(r"^on:\n  pull_request:\n    branches: \[main\]", WORKFLOW, re.M)


def test_engine_job_runs_pytest_from_the_lockfile():
    job = _job("engine-tests")
    assert "uv sync --locked --directory engine" in job
    assert "uv run --locked --directory engine pytest" in job
    # A failing pytest must fail the step, so it may not be softened.
    assert "|| true" not in job


def test_lint_job_runs_the_lint_script_and_does_not_ignore_errors():
    job = _job("platform-lint")
    assert "npm ci" in job
    assert "run: npm run lint" in job
    assert "|| true" not in job
    scripts = json.loads((REPO / "platform" / "package.json").read_text())["scripts"]
    assert scripts["lint"] == "next lint"


def test_lint_config_does_not_switch_rules_off():
    config = (REPO / "platform" / "eslint.config.mjs").read_text(encoding="utf-8")
    assert "next/core-web-vitals" in config
    assert not re.search(r"""["'](off|0)["']|rules\s*:""", config)


def test_build_job_runs_the_next_build():
    job = _job("platform-build")
    assert "npm ci" in job
    assert "run: npm run build" in job
    assert "|| true" not in job


def test_no_step_may_fail_silently():
    assert "continue-on-error" not in WORKFLOW


def test_installs_use_the_lockfiles():
    assert "npm install" not in WORKFLOW
    assert "uv pip" not in WORKFLOW
    assert (REPO / "platform" / "package-lock.json").is_file()
    assert (REPO / "engine" / "uv.lock").is_file()


def test_needs_no_secrets_or_provider_keys():
    assert "secrets." not in WORKFLOW
    assert "API_KEY" not in WORKFLOW
    assert not re.search(r"^\s*env:", WORKFLOW, re.M)


def test_readme_documents_the_pipeline_checks():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert ".github/workflows/ci.yml" in readme
    for command in ("uv run --locked pytest", "npm run lint", "npm run build"):
        assert command in readme
