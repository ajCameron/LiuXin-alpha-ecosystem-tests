"""Prove candidate wheels are built from their retained sdist, not checkout extras."""

import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from build_ecosystem_candidates import build


def test_private_sources_are_rejected_before_opening_them(tmp_path):
    manifest = {
        "repositories": {"private-repo": {"publication": "private"}},
        "packages": [{"name": "private", "repository": "private-repo"}],
    }
    output = tmp_path / "release"
    with pytest.raises(ValueError, match="Private repositories"):
        build(manifest, tmp_path / "unread-private-sources", output, {"private-repo"})
    assert not output.exists()


def test_candidate_wheel_is_built_from_the_sdist(tmp_path):
    root = tmp_path / "sources/demo-repo"
    package = root / "src/demo"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("VALUE = 1\n")
    (package / "checkout_only.py").write_text("VALUE = 'must not enter release'\n")
    (root / "pyproject.toml").write_text(
        '[build-system]\nrequires=["setuptools>=77", "wheel"]\nbuild-backend="setuptools.build_meta"\n'
        '[project]\nname="demo"\nversion="1.0"\nrequires-python=">=3.14"\n'
        '[tool.setuptools.packages.find]\nwhere=["src"]\n'
    )
    (root / "MANIFEST.in").write_text("exclude src/demo/checkout_only.py\n")
    for args in (
        ["init", "-q"],
        ["config", "user.name", "Fixture"],
        ["config", "user.email", "fixture@example.invalid"],
        ["add", "."],
        ["-c", "commit.gpgsign=false", "commit", "-qm", "source"],
    ):
        subprocess.run(["git", *args], cwd=root, check=True)
    manifest = {
        "packages": [
            {
                "name": "demo",
                "repository": "demo-repo",
                "project": ".",
                "requires_python": ">=3.14",
                "dependencies": [],
                "optional_dependencies": {},
                "entry_points": {},
            }
        ]
    }
    output = tmp_path / "release"
    assert build(manifest, tmp_path / "sources", output, {"demo-repo"}) == 0
    wheel = next((output / "artifacts/demo").glob("*.whl"))
    with ZipFile(wheel) as archive:
        assert "demo/__init__.py" in archive.namelist()
        assert "demo/checkout_only.py" not in archive.namelist()
    record = json.loads((output / "candidate.json").read_text())
    assert len(record["packages"]["demo"]["artifacts"]) == 2
    assert (package / "checkout_only.py").is_file()
    (package / "__init__.py").write_text("VALUE = 2\n")
    refused = tmp_path / "dirty-release"
    assert build(manifest, tmp_path / "sources", refused, {"demo-repo"}) == 1
    report = json.loads((refused / "build-report.json").read_text())
    assert "Commit source" in report["packages"][0]["error"]
