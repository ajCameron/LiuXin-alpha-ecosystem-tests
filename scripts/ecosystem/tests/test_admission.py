"""Admission checks real archives without granting release-gate evidence."""

import copy
import io
import json
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import prepare_ecosystem_upload as upload
from ecosystem.runner import identity
from verify_ecosystem_gate import verify

from ecosystem import admission


@pytest.fixture
def release(tmp_path):
    package = {
        "name": "demo",
        "repository": "demo-repo",
        "project": ".",
        "environment": "host",
        "suites": ["demo"],
        "extras": [],
        "excluded_extras": [],
        "dependencies": [],
        "optional_dependencies": {},
        "requires_python": ">=3.14",
        "entry_points": {},
    }
    manifest = {
        "schema_version": 1,
        "packages": [package],
        "environments": {"host": {"python": "3.14"}},
        "suites": [
            {
                "id": "demo",
                "package": "demo",
                "environment": "host",
                "paths": ["tests"],
                "required_files": ["dist/loader.zip"],
                "fixture_environment": {"FIXTURE_DIR": "fixtures"},
            }
        ],
    }
    candidate = {
        "schema_version": 1,
        "manifest_sha256": identity(manifest),
        "packages": {
            "demo": {
                "version": "1.0",
                "source_commit": "a" * 40,
                "repository": "demo-repo",
                "project": ".",
            }
        },
    }
    files = {
        "pyproject.toml": b'[project]\nname="demo"\nversion="1.0"\nrequires-python=">=3.14"\n',
        "tests/test_demo.py": b"def test_demo(): assert True\n",
        "dist/loader.zip": b"loader",
        "fixtures/data.json": b"{}",
    }
    directory = tmp_path / "demo"
    directory.mkdir()

    def build(*, omit=None, wheel_name="demo-1.0-py3-none-any.whl", extra_metadata=""):
        for old in directory.iterdir():
            old.unlink()
        with tarfile.open(directory / "demo-1.0.tar.gz", "w:gz") as archive:
            for name, data in files.items():
                if name == omit:
                    continue
                member = tarfile.TarInfo("demo-1.0/" + name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
        with zipfile.ZipFile(directory / wheel_name, "w") as archive:
            archive.writestr("demo.py", "VALUE=1\n")
            archive.writestr(
                "demo-1.0.dist-info/METADATA",
                (
                    "Metadata-Version: 2.1\nName: demo\nVersion: 1.0\n"
                    "Requires-Python: >=3.14\n" + extra_metadata
                ),
            )
        return admission.admit(manifest, candidate, tmp_path)

    return manifest, candidate, build, directory


def test_complete_archives_are_admitted_but_not_release_evidence(release):
    manifest, _, build, _ = release
    report = build()
    assert report["status"] == "admitted"
    assert len(report["packages"][0]["artifacts"]) == 2
    with pytest.raises(ValueError, match="passed pinned"):
        verify(report, manifest, {}, [])


def test_private_repository_stays_in_inventory_but_out_of_candidates(release):
    manifest, candidate, build, directory = release
    private = copy.deepcopy(manifest["packages"][0])
    private.update(name="private-demo", repository="private-repo")
    manifest["packages"].append(private)
    manifest["repositories"] = {"private-repo": {"publication": "private"}}
    candidate["manifest_sha256"] = identity(manifest)
    report = build()
    assert report["status"] == "admitted"
    assert report["complete_inventory"] is False
    assert report["repositories"] == ["demo-repo"]
    with pytest.raises(ValueError, match="Private repositories"):
        admission.admit(manifest, candidate, directory.parent, ["private-repo"])


@pytest.mark.parametrize(
    "missing", ["tests/test_demo.py", "dist/loader.zip", "fixtures/data.json"]
)
def test_missing_packaged_test_inputs_fail(release, missing):
    _, _, build, _ = release
    report = build(omit=missing)
    assert report["status"] == "failed"
    assert "missing archive fixture" in report["packages"][0]["error"]


@pytest.mark.parametrize(
    "filename",
    [
        "demo-1.0-cp313-cp313-manylinux_2_28_x86_64.whl",
        "demo-1.0-cp314-cp314-win_amd64.whl",
    ],
)
def test_incompatible_native_wheel_fails(release, filename):
    _, _, build, _ = release
    report = build(wheel_name=filename)
    assert "compatible wheel" in report["packages"][0]["error"]


def test_changed_artifact_bytes_fail_retained_candidate(release):
    _, candidate, build, directory = release
    report = build()
    candidate["packages"]["demo"]["artifacts"] = report["packages"][0]["artifacts"]
    candidate["packages"]["demo"]["artifacts"][0]["sha256"] = "0" * 64
    assert "hashes differ" in build()["packages"][0]["error"]


def test_undeclared_wheel_dependency_fails(release):
    _, _, build, _ = release
    report = build(extra_metadata="Requires-Dist: unexpected>=1\n")
    assert "dependencies differ" in report["packages"][0]["error"]


def test_repository_admission_cannot_claim_complete_inventory(release):
    manifest, candidate, build, directory = release
    build()
    other = copy.deepcopy(manifest["packages"][0])
    other.update(name="other", repository="other-repo")
    manifest["packages"].append(other)
    candidate["manifest_sha256"] = identity(manifest)
    report = admission.admit(manifest, candidate, directory.parent, ["demo-repo"])
    assert report["status"] == "admitted"
    assert report["complete_inventory"] is False
    with pytest.raises(ValueError, match="inventory differs"):
        admission.admit(manifest, candidate, directory.parent)


def test_upload_uses_admitted_bytes_and_refuses_changed_files(release, tmp_path):
    manifest, candidate, build, directory = release
    candidate["packages"]["demo"]["artifacts"] = build()["packages"][0]["artifacts"]
    report = admission.admit(manifest, candidate, directory.parent)
    destination = tmp_path / "upload"
    upload.prepare(manifest, candidate, report, directory.parent, destination)
    assert {p.name for p in destination.iterdir()} == {
        p.name for p in directory.iterdir()
    }
    wheel = next(directory.glob("*.whl"))
    with wheel.open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="differ"):
        upload.prepare(
            manifest, candidate, report, directory.parent, tmp_path / "changed-upload"
        )
    assert not (tmp_path / "changed-upload").exists()


def test_index_verification_downloads_and_checks_published_bytes(monkeypatch):
    import hashlib

    payload = b"retained distribution"
    sha = hashlib.sha256(payload).hexdigest()
    candidate = {
        "packages": {
            "demo": {
                "version": "1.0",
                "artifacts": [{"filename": "demo.whl", "sha256": sha}],
            }
        }
    }
    metadata = json.dumps(
        {
            "urls": [
                {
                    "filename": "demo.whl",
                    "digests": {"sha256": sha},
                    "url": "https://test-files.pythonhosted.org/demo.whl",
                }
            ]
        }
    ).encode()
    monkeypatch.setattr(
        upload, "fetch", lambda url: metadata if url.endswith("/json") else payload
    )
    upload.check_index(candidate, allow_missing=False)
    monkeypatch.setattr(
        upload, "fetch", lambda url: metadata if url.endswith("/json") else b"changed"
    )
    with pytest.raises(ValueError, match="Published bytes differ"):
        upload.check_index(candidate, allow_missing=False)


def test_missing_distributions_accumulate(release):
    manifest, candidate, build, directory = release
    build()
    extra = copy.deepcopy(manifest["packages"][0])
    extra["name"] = "second"
    manifest["packages"].append(extra)
    candidate["packages"]["second"] = dict(candidate["packages"]["demo"])
    candidate["manifest_sha256"] = identity(manifest)
    report = admission.admit(manifest, candidate, directory.parent)
    assert [r["status"] for r in report["packages"]] == ["admitted", "failed"]


def test_existing_version_cannot_mix_unrelated_artifacts(monkeypatch):
    candidate = {
        "packages": {
            "demo": {
                "version": "1.0",
                "artifacts": [{"filename": "demo.whl", "sha256": "a" * 64}],
            }
        }
    }
    monkeypatch.setattr(
        upload,
        "fetch",
        lambda url: json.dumps({"urls": [{"filename": "other.whl"}]}).encode(),
    )
    with pytest.raises(ValueError, match="unexpected files"):
        upload.check_index(candidate, allow_missing=True)


def test_mutable_source_and_unexpected_manifest_fail(release):
    manifest, candidate, build, directory = release
    candidate["packages"]["demo"]["source_commit"] = "main"
    assert "immutable source" in build()["packages"][0]["error"]
    candidate["manifest_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="fingerprint"):
        admission.admit(manifest, candidate, directory.parent)


def test_cli_retains_failure_report(tmp_path, monkeypatch):
    manifest = tmp_path / "invalid.json"
    manifest.write_text("{bad")
    output = tmp_path / "evidence"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "admission",
            "--manifest",
            str(manifest),
            "--candidate",
            str(manifest),
            "--artifacts",
            str(tmp_path),
            "--output",
            str(output),
        ],
    )
    assert admission.main() == 1
    assert json.loads((output / "report.json").read_text())["status"] == "failed"
    with pytest.raises(SystemExit):
        admission.main()
