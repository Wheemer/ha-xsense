"""Guard CI/release workflow gating against regressions."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def _workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _triggers(workflow):
    # PyYAML parses the bare ``on`` key as boolean True.
    return workflow.get("on", workflow.get(True))


def test_ci_workflows_run_on_release_branches():
    for name in ("tests.yaml", "validate.yaml", "codeql-analysis.yaml"):
        triggers = _triggers(_workflow(name))
        for event in ("push", "pull_request"):
            assert "main" in triggers[event]["branches"], (name, event)
            assert "release/**" in triggers[event]["branches"], (name, event)


def test_all_workflow_jobs_have_timeouts():
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in workflow["jobs"].items():
            if "uses" in job:  # Reusable-workflow caller; timeouts live inside.
                continue
            assert job.get("timeout-minutes"), (path.name, job_name)


def test_release_is_gated_on_tests_and_validation():
    workflow = _workflow("release.yaml")
    jobs = workflow["jobs"]
    assert jobs["tests"]["uses"] == "./.github/workflows/tests.yaml"
    assert jobs["validate"]["uses"] == "./.github/workflows/validate.yaml"
    assert jobs["release"]["needs"] == ["tests", "validate"]
    for name in ("tests.yaml", "validate.yaml"):
        assert "workflow_call" in _triggers(_workflow(name))


def test_release_builds_asset_before_publishing():
    steps = _workflow("release.yaml")["jobs"]["release"]["steps"]
    names = [step["name"] for step in steps]
    build = steps[names.index("Verify tag and build release asset")]["run"]
    publish = steps[names.index("Create GitHub Release")]["run"]
    assert names.index("Verify tag and build release asset") < names.index(
        "Create GitHub Release"
    )
    assert "scripts/build-release-zip.py" in build
    assert "gh release create" not in build
    # New releases are created as drafts, given their asset, then published.
    assert "--draft" in publish
    assert publish.index("gh release upload") < publish.rindex("gh release edit")


def test_release_manual_dispatch_takes_an_existing_tag():
    triggers = _triggers(_workflow("release.yaml"))
    tag_input = triggers["workflow_dispatch"]["inputs"]["tag"]
    assert tag_input["required"] is True


def test_tests_workflow_has_lint_coverage_and_forward_compat_jobs():
    jobs = _workflow("tests.yaml")["jobs"]
    lint_steps = jobs["lint"]["steps"]
    assert any("ruff check" in step.get("run", "") for step in lint_steps)
    coverage_steps = jobs["coverage"]["steps"]
    assert any("--cov=custom_components/xsense" in step.get("run", "") for step in coverage_steps)
    assert any("--cov-fail-under" in step.get("run", "") for step in coverage_steps) is False
    assert jobs["forward-compat"]["continue-on-error"] is True
