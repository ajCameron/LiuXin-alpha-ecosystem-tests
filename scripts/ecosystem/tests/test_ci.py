"""Execute the workflow's scope decision with local and cross-repository inputs."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/ecosystem.yml").read_text())
SCOPE = next(s for s in WORKFLOW["jobs"]["scope"]["steps"] if s.get("id") == "scope")


def scope(tmp_path, **overrides):
    env = {
        **os.environ,
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        "BASE_SHA": "a" * 40,
        "EVENT_NAME": "pull_request",
        "ECOSYSTEM_REF": "b" * 40,
        "CANDIDATE_REPOSITORY": "ajCameron/LiuXin-alpha",
        "CANDIDATE_REF": "c" * 40,
        "CANDIDATE_PROJECT": "pyproject.toml",
        "GITHUB_OUTPUT": str(tmp_path / "outputs"),
        **overrides,
    }
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", SCOPE["run"]],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result, Path(env["GITHUB_OUTPUT"])


def test_module_pr_uses_reviewed_ecosystem_without_fetching_caller_base(tmp_path):
    # This directory has no Git repository. Fetching a module PR base from the
    # ecosystem repository would fail; an immutable reusable call bypasses it.
    result, output = scope(tmp_path)
    assert result.returncode == 0, result.stderr
    assert output.read_text() == "upgrade=true\n"


@pytest.mark.parametrize(
    "overrides",
    [
        {"ECOSYSTEM_REF": "main"},
        {"CANDIDATE_REF": "main"},
        {"CANDIDATE_REPOSITORY": ""},
        {"CANDIDATE_REF": ""},
        {"CANDIDATE_PROJECT": "../pyproject.toml"},
        {"CANDIDATE_PROJECT": "/tmp/pyproject.toml"},
    ],
)
def test_reusable_call_rejects_mutable_or_incomplete_inputs(tmp_path, overrides):
    result, output = scope(tmp_path, **overrides)
    assert result.returncode != 0
    assert not output.exists()


@pytest.mark.parametrize(
    "changed,expected",
    [
        ("ecosystem/manifest.json", "true"),
        ("scripts/build_ecosystem_candidates.py", "true"),
        ("scripts/check_ecosystem_artifacts.py", "true"),
        ("scripts/prepare_ecosystem_upload.py", "true"),
        ("scripts/install_ecosystem_tools.py", "true"),
        ("requirements-release.txt", "true"),
        ("README.md", "false"),
    ],
)
def test_own_pr_scopes_actual_diff(tmp_path, changed, expected):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=tmp_path, text=True, stderr=subprocess.PIPE
        ).strip()

    git("init", "-q")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.invalid")
    git("commit", "--allow-empty", "-qm", "base")
    base = git("rev-parse", "HEAD")
    git("remote", "add", "origin", str(tmp_path))
    path = tmp_path / changed
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("changed\n")
    git("add", changed)
    git("commit", "-qm", "change")
    result, output = scope(
        tmp_path,
        BASE_SHA=base,
        ECOSYSTEM_REF="",
        CANDIDATE_REPOSITORY="",
        CANDIDATE_REF="",
    )
    assert result.returncode == 0, result.stderr
    assert output.read_text() == f"upgrade={expected}\n"
