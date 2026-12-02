"""Tests for the structure of the GitHub workflows."""

import re
from pathlib import Path
from typing import Any

import yaml
from release_check import REQUIRED_WORKFLOWS

WORKFLOWS = Path(__file__).parent.parent / ".github" / "workflows"


def _load(name: str) -> dict[Any, Any]:
    data = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _on(workflow: dict[Any, Any]) -> dict[str, Any]:
    # PyYAML reads the key `on:` as the boolean True.
    on = workflow[True]
    assert isinstance(on, dict)
    return on


def _all() -> dict[str, dict[Any, Any]]:
    return {path.name: _load(path.name) for path in sorted(WORKFLOWS.glob("*.yml"))}


def _runs_on_push_to_main(workflow: dict[Any, Any]) -> bool:
    push = _on(workflow).get("push")
    return isinstance(push, dict) and "main" in push.get("branches", [])


def test_required_workflows_match() -> None:
    """The workflows run on a push to main are the ones auto-release waits for."""
    names = sorted(wf["name"] for wf in _all().values() if _runs_on_push_to_main(wf))
    assert names == sorted(REQUIRED_WORKFLOWS)
    assert sorted(_on(_load("auto-release.yml"))["workflow_run"]["workflows"]) == names


def test_required_workflows_have_one_job_named_like_them() -> None:
    """Each required workflow has one job with its name: the required check names on main."""
    for workflow in _all().values():
        if _runs_on_push_to_main(workflow):
            assert list(workflow["jobs"]) == [workflow["name"]]


def test_auto_release_triggers_and_permissions() -> None:
    """auto-release runs only after CI on main, never by hand or for a PR, and only the release job can write."""
    workflow = _load("auto-release.yml")
    on = _on(workflow)
    assert set(on) == {"workflow_run"}
    assert on["workflow_run"]["branches"] == ["main"]
    assert workflow["permissions"] == {}
    writers = [
        name
        for name, job in workflow["jobs"].items()
        if job.get("permissions", {}).get("contents") == "write"
    ]
    assert writers == ["release"]
    assert workflow["jobs"]["release"]["uses"] == "./.github/workflows/release.yml"


def test_auto_release_guard() -> None:
    """The decide job goes on only for a successful push run on main from this repository."""
    guard = _load("auto-release.yml")["jobs"]["decide"]["if"]
    for condition in (
        "github.event.workflow_run.conclusion == 'success'",
        "github.event.workflow_run.event == 'push'",
        "github.event.workflow_run.head_branch == 'main'",
        "github.event.workflow_run.head_repository.full_name == github.repository",
    ):
        assert condition in guard
    assert "workflow_dispatch" not in guard


def test_no_dry_run_or_dispatch_left() -> None:
    """No release workflow has a dry run or a sha input any more."""
    for name in ("auto-release.yml", "release.yml"):
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        assert "dry_run" not in text
        assert "workflow_dispatch" not in text
        assert "inputs.sha ||" not in text


def test_auto_release_tag_step_fails_only_on_a_tag_elsewhere() -> None:
    """A tag already on the commit goes on (the 403 recovery); only a tag on another commit fails."""
    steps = _load("auto-release.yml")["jobs"]["decide"]["steps"]
    [step] = [s for s in steps if s.get("name") == "The tag"]
    assert '[ -n "$tagged" ] && [ "$tagged" != "$SHA" ]' in step["run"]


def test_auto_release_skips_a_release_that_exists() -> None:
    """A second run for the same merge ends in decide once the release exists, before release=true."""
    steps = _load("auto-release.yml")["jobs"]["decide"]["steps"]
    [step] = [s for s in steps if s.get("name") == "The tag"]
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"  # noqa: S105 -- GitHub Actions expression
    assert step["env"]["GH_REPO"] == "${{ github.repository }}"
    run = step["run"]
    assert 'gh release view "$TAG"' in run
    assert run.index('gh release view "$TAG"') < run.index('echo "release=true"')


def test_concurrency_group_per_event_and_commit() -> None:
    """One group per event and commit, at workflow level, never cancelling a running release."""
    concurrency = _load("auto-release.yml")["concurrency"]
    assert "github.event.workflow_run.event" in concurrency["group"]
    assert "github.event.workflow_run.head_sha" in concurrency["group"]
    assert concurrency["cancel-in-progress"] is False


def test_release_triggers_and_permissions() -> None:
    """Release runs only when auto-release calls it, with a tag and a commit."""
    workflow = _load("release.yml")
    on = _on(workflow)
    assert set(on) == {"workflow_call"}
    assert set(on["workflow_call"]["inputs"]) == {"tag", "sha"}
    assert workflow["permissions"] == {}
    assert workflow["jobs"]["release"]["permissions"] == {"contents": "write"}


def test_release_takes_the_tag_from_inputs() -> None:
    """The tag and the commit come from the inputs only; every release is a full one."""
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert "ref: ${{ inputs.sha }}" in text
    assert "inputs.tag" in text
    assert "github.ref" not in text
    assert "--prerelease" not in text


def test_release_is_shell_only() -> None:
    """release.yml runs no release-rule script; the zip build it runs is the released commit's own."""
    assert "release_check" not in (WORKFLOWS / "release.yml").read_text(encoding="utf-8")


def test_no_github_sha_in_release_workflows() -> None:
    """The release workflows never use the default branch's head as the commit."""
    for name in ("auto-release.yml", "release.yml"):
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        assert "github.sha" not in text
        assert "GITHUB_SHA" not in text


def test_version_check() -> None:
    """version-check runs on pull_request only, with one job named version-check, against the merge base."""
    workflow = _load("version-check.yml")
    on = _on(workflow)
    assert set(on) == {"pull_request"}
    assert "edited" in on["pull_request"]["types"]
    assert workflow["permissions"] == {}
    assert list(workflow["jobs"]) == ["version-check"]
    assert "git merge-base" in (WORKFLOWS / "version-check.yml").read_text(encoding="utf-8")


def test_version_check_passes_the_title_through_env() -> None:
    """The PR title reaches the script through env and --title=, never inside run."""
    steps = _load("version-check.yml")["jobs"]["version-check"]["steps"]
    [step] = [s for s in steps if "release_check.py" in s.get("run", "")]
    assert step["env"]["PR_TITLE"] == "${{ github.event.pull_request.title }}"
    assert '--title="$PR_TITLE"' in step["run"]
    assert "pull_request.title" not in step["run"]


def test_no_pull_request_target() -> None:
    """No workflow uses pull_request_target."""
    for workflow in _all().values():
        assert "pull_request_target" not in _on(workflow)


def test_no_expressions_inside_run_blocks() -> None:
    """Values reach run: scripts through env:, never as ${{ }} inside the script."""
    for name, workflow in _all().items():
        for job in workflow["jobs"].values():
            for step in job.get("steps", []):
                assert not re.search(r"\$\{\{", step.get("run", "")), (
                    f"{name}: {step.get('name', step['run'])}"
                )


def test_release_workflows_run_bash_with_pipefail() -> None:
    """`shell: bash` makes run steps use -eo pipefail, so a failed git ls-remote in a pipe fails the step."""
    for name in ("auto-release.yml", "release.yml", "version-check.yml"):
        assert _load(name)["defaults"] == {"run": {"shell": "bash"}}, name


def test_release_uploads_the_zip() -> None:
    """release.yml builds the zip from the released commit and attaches it to the release."""
    steps = _load("release.yml")["jobs"]["release"]["steps"]
    runs = [s.get("run", "") for s in steps]
    build = next(i for i, run in enumerate(runs) if "build_zip.py" in run)
    create = next(i for i, run in enumerate(runs) if "gh release create" in run)
    assert build < create
    assert "coop_dk.zip" in runs[create]


def test_hassfest_and_hacs_run_on_pull_requests() -> None:
    """hassfest and hacs run on every PR as well as on main, so they can be required checks."""
    for name in ("hassfest.yml", "hacs.yml"):
        on = _on(_load(name))
        assert "pull_request" in on, name
        assert on["push"]["branches"] == ["main"], name


def test_release_job_uses_only_checkout() -> None:
    """The job that can write contents runs no third-party action but checkout."""
    steps = _load("release.yml")["jobs"]["release"]["steps"]
    uses = [s["uses"].split("@")[0] for s in steps if "uses" in s]
    assert uses == ["actions/checkout"]


def test_pre_commit_workflow() -> None:
    """pre-commit runs on push to main and PRs with timeout, PR-only concurrency, and --all-files."""
    workflow = _load("pre-commit.yml")
    assert workflow["name"] == "pre-commit"
    on = _on(workflow)
    assert on["push"]["branches"] == ["main"]
    assert "pull_request" in on
    assert workflow["permissions"] == {"contents": "read"}
    assert (
        workflow["concurrency"]["cancel-in-progress"]
        == "${{ github.event_name == 'pull_request' }}"
    )
    assert list(workflow["jobs"]) == ["pre-commit"]
    job = workflow["jobs"]["pre-commit"]
    assert job["timeout-minutes"] == 10
    checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False
    run_steps = [s["run"] for s in job["steps"] if "run" in s]
    assert any("pre-commit" in run and "--all-files" in run for run in run_steps)


def test_gitleaks_workflow_pins_version_timeout_and_concurrency() -> None:
    """gitleaks.yml pins GITLEAKS_VERSION to match the gitleaks/gitleaks hook in .pre-commit-config.yaml."""
    workflow = _load("gitleaks.yml")
    on = _on(workflow)
    assert on.get("schedule"), "gitleaks.yml must have a weekly schedule trigger"
    assert "workflow_dispatch" in on
    assert (
        workflow["concurrency"]["cancel-in-progress"]
        == "${{ github.event_name == 'pull_request' }}"
    )
    job = workflow["jobs"]["gitleaks"]
    assert job["timeout-minutes"] == 10
    step = next(
        s for s in job["steps"] if s.get("uses", "").startswith("gitleaks/gitleaks-action@")
    )
    version = step["env"]["GITLEAKS_VERSION"]
    assert version == "8.30.1"
    config_text = (WORKFLOWS.parent.parent / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    match = re.search(
        r"repo:\s*https://github\.com/gitleaks/gitleaks\s*\n\s*rev:\s*[0-9a-f]{40}\s+#\s*frozen:\s*v(\S+)",
        config_text,
    )
    assert match is not None, "gitleaks/gitleaks repo entry with '# frozen: v...' not found"
    assert match.group(1) == version


def test_every_job_has_timeout_minutes() -> None:
    """Every runner job in every workflow sets timeout-minutes."""
    for name, workflow in _all().items():
        for job_name, job in workflow["jobs"].items():
            if "uses" in job:
                continue
            timeout = job.get("timeout-minutes")
            assert isinstance(timeout, int) and timeout > 0, (
                f"{name}: job {job_name!r} is missing timeout-minutes"
            )


def test_pull_request_workflows_have_pr_only_concurrency() -> None:
    """Every workflow triggered by pull_request cancels superseded PR runs only."""
    for name, workflow in _all().items():
        if "pull_request" not in _on(workflow):
            continue
        concurrency = workflow.get("concurrency")
        assert isinstance(concurrency, dict), f"{name}: missing concurrency block"
        assert concurrency.get("group"), f"{name}: concurrency missing group"
        assert (
            concurrency.get("cancel-in-progress") == "${{ github.event_name == 'pull_request' }}"
        ), f"{name}: concurrency must cancel PR runs only"


def test_pre_commit_config_hooks_and_pins() -> None:
    """Pre-commit hooks are SHA-pinned, keep no-commit-to-branch, and omit no-push-to-main."""
    config = yaml.safe_load(
        (WORKFLOWS.parent.parent / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    )
    assert isinstance(config, dict)
    hook_ids: list[str] = []
    for repo in config["repos"]:
        assert repo["repo"] != "local"
        assert re.fullmatch(r"[0-9a-f]{40}", repo["rev"]), repo["repo"]
        hook_ids.extend(hook["id"] for hook in repo["hooks"])
    assert "no-push-to-main" not in hook_ids
    for expected in (
        "no-commit-to-branch",
        "check-yaml",
        "check-json",
        "check-toml",
        "end-of-file-fixer",
        "trailing-whitespace",
        "detect-private-key",
        "check-added-large-files",
        "gitleaks",
        "actionlint",
        "zizmor",
        "ruff-check",
    ):
        assert expected in hook_ids
