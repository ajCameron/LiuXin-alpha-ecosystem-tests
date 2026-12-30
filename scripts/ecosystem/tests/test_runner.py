"""Exercise isolation, release selection, artifact trust and coverage failures."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tarfile
import types
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ecosystem.import_guard import InstalledOnly
from ecosystem.pytest_guard import Guard
from verify_ecosystem_gate import verify, verify_project

from ecosystem import inventory, runner


def file_row(filename, *, kind="bdist_wheel", yanked=False, python=">=3.14"):
    return {
        "filename": filename,
        "packagetype": kind,
        "yanked": yanked,
        "requires_python": python,
        "url": "https://test-files.pythonhosted.org/" + filename,
        "digests": {"sha256": "a" * 64},
    }


def release(version):
    return [
        file_row(f"demo-{version}-py3-none-any.whl"),
        file_row(f"demo-{version}.tar.gz", kind="sdist"),
    ]


def test_latest_does_not_backtrack_when_newest_wheel_is_missing():
    data = {"releases": {"1.0": release("1.0"), "2.0": release("2.0")[1:]}}
    with pytest.raises(ValueError, match="compatible wheel"):
        runner.choose_release("demo", data, ["py3-none-any"], "3.14.0", True)


def test_latest_prerelease_yank_and_interpreter_rules():
    data = {
        "releases": {
            "1.0": release("1.0"),
            "2.0a1": release("2.0a1"),
            "3.0": release("3.0"),
        }
    }
    for row in data["releases"]["3.0"]:
        row["yanked"] = True
    assert (
        runner.choose_release("demo", data, ["py3-none-any"], "3.14.0", False)[0]
        == "1.0"
    )
    assert (
        runner.choose_release("demo", data, ["py3-none-any"], "3.14.0", True)[0]
        == "2.0a1"
    )
    with pytest.raises(ValueError, match="no eligible"):
        runner.choose_release("demo", data, ["py3-none-any"], "3.13.0", True)


@pytest.mark.parametrize(
    "mutation",
    [
        {"filename": "../escape.whl"},
        {"filename": "bad\\name.whl"},
        {"url": "https://files.pythonhosted.org/demo.whl"},
        {"url": "http://test-files.pythonhosted.org/demo.whl"},
        {"sha256": ""},
    ],
)
def test_artifacts_cannot_cross_index_or_escape_directory(mutation):
    row = runner.artifact(release("1.0")[0]) | mutation
    with pytest.raises(ValueError):
        runner.check_artifact(row, "testpypi")


def test_hash_mismatch_is_not_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "fetch", lambda url: b"substituted")
    with pytest.raises(ValueError, match="hash mismatch"):
        runner.download(runner.artifact(release("1.0")[0]), tmp_path, "testpypi")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "name,kind", [("../../escape", "file"), ("pkg/link", "symlink")]
)
def test_source_archive_rejects_traversal_and_links(tmp_path, name, kind):
    path = tmp_path / "source.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo(name)
        if kind == "symlink":
            member.type, member.linkname = tarfile.SYMTYPE, "/etc/passwd"
        archive.addfile(member)
    with pytest.raises(ValueError):
        runner.unpack(path, tmp_path / "source")


def test_clean_environment_ignores_parent_checkout_and_credentials(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("PYTHONPATH", "/checkout/src")
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "https://unexpected.invalid")
    monkeypatch.setenv("LIUXIN_BASE_DIR", "/user/library")
    monkeypatch.setenv("LIUXIN_TEST_POSTGRES_URL", "postgresql://fixture")
    monkeypatch.setenv("LIUXIN_UNRAR", "/reviewed-tools/unrar")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1")
    monkeypatch.setenv("HYPOTHESIS_STORAGE_DIRECTORY", "/checkout/.hypothesis")
    clean = runner.clean_environment(tmp_path)
    assert "PYTHONPATH" not in clean and "PIP_EXTRA_INDEX_URL" not in clean
    assert Path(clean["LIUXIN_BASE_DIR"]).is_relative_to(tmp_path)
    assert clean["LIUXIN_TEST_POSTGRES_URL"] == "postgresql://fixture"
    assert clean["LIUXIN_UNRAR"] == "/reviewed-tools/unrar"
    assert "SOURCE_DATE_EPOCH" not in clean
    assert Path(clean["HYPOTHESIS_STORAGE_DIRECTORY"]).is_relative_to(tmp_path)
    assert Path(clean["HOME"]).is_relative_to(tmp_path)


def test_inventory_detects_new_distributions_and_extras(tmp_path):
    project = tmp_path / "repo/pyproject.toml"
    project.parent.mkdir()
    project.write_text(
        '[project]\nname="demo"\nversion="1"\n[project.optional-dependencies]\noptional=[]\n'
    )
    manifest = {
        "repositories": {"repo": {"patterns": ["pyproject.toml"]}},
        "packages": [],
    }
    assert inventory.audit(manifest, tmp_path) == ["Unreviewed distribution: demo"]
    facts = inventory.discover(tmp_path, manifest["repositories"])["demo"]
    manifest["packages"] = [
        {"name": "demo", **facts, "extras": [], "excluded_extras": []}
    ]
    assert inventory.audit(manifest, tmp_path) == ["demo: inventory drift in extras"]


def settings(tmp_path):
    return {
        "prefixes": ["ecosystem_demo"],
        "site": str(tmp_path / "site"),
        "excluded_tests": {},
    }


def test_guard_reports_source_shadowing(tmp_path, monkeypatch):
    module = types.ModuleType("ecosystem_demo")
    module.__file__ = str(tmp_path / "checkout/ecosystem_demo.py")
    monkeypatch.setitem(sys.modules, "ecosystem_demo", module)
    guard = Guard(settings(tmp_path), tmp_path / "report.json")
    guard.check_origins()
    assert "Source import" in guard.violations[0]


def test_guard_rejects_unexplained_skips_and_writes_failure(tmp_path):
    guard = Guard(settings(tmp_path), tmp_path / "report.json")
    report = types.SimpleNamespace(
        nodeid="test_optional",
        when="setup",
        outcome="skipped",
        longrepr="missing optional backend",
        skipped=True,
        failed=False,
    )
    guard.pytest_runtest_logreport(report)
    session = types.SimpleNamespace(exitstatus=0)
    guard.pytest_sessionfinish(session, 0)
    assert session.exitstatus == 1
    assert json.loads((tmp_path / "report.json").read_text())["violations"]


def test_guard_accounts_for_explicit_live_exclusions_and_stale_rules(tmp_path):
    configuration = settings(tmp_path)
    configuration["excluded_tests"] = {
        "live": "Requires external credentials",
        "removed": "Old exclusion",
    }
    guard = Guard(configuration, tmp_path / "report.json")
    items = [types.SimpleNamespace(nodeid=name) for name in ("offline", "live")]
    config = types.SimpleNamespace(
        hook=types.SimpleNamespace(pytest_deselected=lambda **kw: None)
    )
    guard.pytest_collection_modifyitems(config, items)
    assert [item.nodeid for item in items] == ["offline"]
    assert guard.excluded[0]["nodeid"] == "live"
    assert guard.violations == ["Stale exclusion: removed"]


def test_failed_suite_does_not_stop_later_suites(tmp_path):
    args = types.SimpleNamespace(output=tmp_path, lane="latest", index="testpypi")
    instance = runner.Runner(args, {}, {})

    def failure():
        raise RuntimeError("fixture failure")

    assert not instance.stage("first-suite", failure)
    assert instance.stage("second-suite", lambda: None)
    assert [s["status"] for s in instance.report["stages"]] == ["failed", "passed"]


def candidate():
    manifest = {
        "packages": [{"name": "demo"}],
        "environments": {"host": {}},
        "suites": [{"id": "demo"}],
    }
    lock = {
        "schema_version": 1,
        "index": "testpypi",
        "manifest_sha256": runner.identity(manifest),
        "packages": {
            "demo": {
                "version": "1.0",
                "artifacts": [runner.artifact(f) for f in release("1.0")],
            }
        },
        "dependencies": {
            "host": [
                {
                    "name": "pytest",
                    "version": "8.0",
                    "filename": "pytest-8.0-py3-none-any.whl",
                    "url": "https://files.pythonhosted.org/pytest-8.0-py3-none-any.whl",
                    "sha256": "b" * 64,
                }
            ]
        },
    }
    report = {
        "status": "passed",
        "lane": "pinned",
        "index": "testpypi",
        "manifest_sha256": runner.identity(manifest),
        "lock_sha256": runner.identity(lock),
        "stages": [
            {"name": name, "status": "passed"}
            for name in runner.expected_stages(manifest)
        ],
    }
    return manifest, lock, report


@pytest.mark.parametrize("change", ["candidate", "latest", "failed", "artifact"])
def test_gate_rejects_unrelated_or_unverified_evidence(tmp_path, change):
    manifest, lock, report = candidate()
    files = []
    if change == "candidate":
        lock["packages"]["demo"]["version"] = "2.0"
    elif change == "latest":
        report["lane"] = "latest"
    elif change == "failed":
        report["status"] = "incomplete"
    else:
        path = tmp_path / "demo-1.0-py3-none-any.whl"
        path.write_bytes(b"rebuilt")
        files = [path]
    with pytest.raises(ValueError):
        verify(report, manifest, lock, files)


def test_incomplete_baseline_cannot_report_green():
    manifest = json.loads((runner.ROOT / "ecosystem/manifest.json").read_text())
    lock = json.loads((runner.ROOT / "ecosystem/baseline.json").read_text())
    inventory.validate(manifest)
    assert len(manifest["packages"]) >= 124
    lock = copy.deepcopy(lock)
    for package in lock["packages"].values():
        package["artifacts"] = []
    assert any(
        "hashes not recorded" in error
        for error in runner.preflight(manifest, lock, "testpypi")
    )


def test_gate_accepts_complete_matching_candidate_and_rejects_missing_suite():
    manifest, lock, report = candidate()
    verify(report, manifest, lock, [])
    report["stages"] = [s for s in report["stages"] if s["name"] != "suite-demo"]
    with pytest.raises(ValueError, match="omits required"):
        verify(report, manifest, lock, [])


def test_import_guard_stops_source_before_execution(tmp_path, monkeypatch):
    (tmp_path / "ecosystem_demo.py").write_text(
        "raise AssertionError('source executed')"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    guard = InstalledOnly(["ecosystem_demo"], tmp_path / "site")
    with pytest.raises(ImportError, match="source shadowing"):
        guard.find_spec("ecosystem_demo")


@pytest.mark.parametrize(
    "body,success",
    [
        ("def test_ok(): assert True\n", True),
        ('import pytest\ndef test_skip(): pytest.skip("optional missing")\n', False),
        (
            "import pytest\n@pytest.mark.xfail(strict=False)\ndef test_xpass(): pass\n",
            False,
        ),
        ('raise RuntimeError("collection broke")\n', False),
    ],
)
def test_pytest_subprocess_reports_real_outcomes(tmp_path, body, success):
    source = tmp_path / "suite"
    source.mkdir()
    (source / "test_fixture.py").write_text(body)
    configuration = settings(tmp_path) | {
        "suite_root": str(source),
        "evidence": str(tmp_path / "evidence.json"),
        "junit": str(tmp_path / "junit.xml"),
        "paths": ["test_fixture.py"],
    }
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(configuration))
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(runner.ROOT / "scripts/ecosystem/pytest_guard.py"),
            str(path),
        ],
        env=runner.clean_environment(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    evidence = json.loads((tmp_path / "evidence.json").read_text())
    assert (evidence["exit_code"] == 0) == success
    assert (tmp_path / "junit.xml").exists()


def test_command_timeout_keeps_evidence(tmp_path):
    with pytest.raises(subprocess.TimeoutExpired):
        runner.command(
            [
                sys.executable,
                "-u",
                "-c",
                'import time; print("started"); time.sleep(30)',
            ],
            tmp_path,
            runner.clean_environment(tmp_path),
            tmp_path / "timeout.log",
            # The deadline includes starting the process supervisor. Allow it
            # to start on loaded CI workers before timing out the sleeping child.
            timeout=5,
        )
    assert "started" in (tmp_path / "timeout.log").read_text()


def test_invalid_manifest_still_produces_incomplete_report(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{invalid")
    result = subprocess.run(
        [
            sys.executable,
            str(runner.ROOT / "scripts/run_ecosystem_tests.py"),
            "--manifest",
            str(manifest),
            "--output",
            str(tmp_path / "results"),
            "--preflight",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 2
    assert (
        json.loads((tmp_path / "results/report.json").read_text())["status"]
        == "incomplete"
    )


@pytest.mark.parametrize(
    "lane,resolve", [("pinned", False), ("pinned", True), ("latest", False)]
)
def test_private_inventory_stops_public_runner_before_execution(
    tmp_path, monkeypatch, lane, resolve
):
    def forbidden(*args, **kwargs):
        pytest.fail("Private inventory reached public artifact resolution")

    monkeypatch.setattr(runner, "Runner", forbidden)
    args = types.SimpleNamespace(
        manifest=runner.ROOT / "ecosystem/manifest.json",
        lock=runner.ROOT / "ecosystem/baseline.json",
        output=tmp_path / "result",
        lane=lane,
        index="testpypi",
        check_inventory=None,
        resolve_lock=resolve,
        reindex=False,
        preflight=False,
    )
    assert runner.dispatch(args) == 1
    report = json.loads((args.output / "report.json").read_text())
    assert report["status"] == "incomplete"
    assert any("Private repositories" in item for item in report["blockers"])


def test_source_dependency_build_is_recorded_and_changed_build_rejected(tmp_path):
    source = tmp_path / "source-fixture-1.0"
    source.mkdir()
    (source / "setup.py").write_text(
        "from setuptools import setup\nsetup(name='source-fixture', version='1.0', py_modules=['fixture_module'])\n"
    )
    (source / "fixture_module.py").write_text("VALUE = 1\n")
    archive = tmp_path / "source-fixture-1.0.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        stream.add(source, arcname=source.name)
    args = types.SimpleNamespace(
        output=tmp_path / "first", lane="latest", index="testpypi", resolve_lock=False
    )
    instance = runner.Runner(args, {}, {})
    instance.work = tmp_path
    instance.env = runner.clean_environment(tmp_path)
    instance.envs = {"host": {"executable": sys.executable}}
    item = {"name": "source-fixture", "version": "1.0"}
    wheel = instance.dependency_wheel("host", item, archive)
    assert item["built_wheel"]["sha256"] == runner.digest(wheel)
    instance.args.lane = "pinned"
    instance.output = tmp_path / "second"
    rebuilt = instance.dependency_wheel("host", item, archive)
    assert runner.digest(rebuilt) == item["built_wheel"]["sha256"]
    item["built_wheel"]["sha256"] = "0" * 64
    instance.output = tmp_path / "third"
    with pytest.raises(ValueError, match="differs from tested lock"):
        instance.dependency_wheel("host", item, archive)


def test_upgrade_gate_rejects_changed_project_dependencies():
    project = {"name": "demo", "version": "1.0", "dependencies": ["example>=1"]}
    manifest = {"packages": [{"name": "demo", **inventory.project_facts(project)}]}
    lock = {"packages": {"demo": {"version": "1.0"}}}
    verify_project(project, manifest, lock)
    project["dependencies"] = ["example>=2"]
    with pytest.raises(ValueError, match="upgrade differs"):
        verify_project(project, manifest, lock)


def test_reindex_refuses_changed_published_bytes(tmp_path, monkeypatch):
    manifest, lock, report = candidate()
    args = types.SimpleNamespace(
        output=tmp_path, lane="pinned", index="pypi", resolve_lock=False, reindex=True
    )
    instance = runner.Runner(args, manifest, lock)
    instance.envs = {"host": {"tags": ["py3-none-any"], "python": "3.14.0"}}
    published = release("1.0")
    published[0]["digests"]["sha256"] = "c" * 64
    monkeypatch.setattr(
        runner,
        "fetch",
        lambda url: json.dumps({"releases": {"1.0": published}}).encode(),
    )
    with pytest.raises(ValueError, match="tested artifact bytes"):
        instance.resolve({"name": "demo", "environment": "host"})


def test_fresh_venv_imports_actual_wheel_without_checkout(tmp_path):
    """Install an actual tiny wheel offline, then prove isolated import provenance."""
    wheel = tmp_path / "ecosystem_demo-1.0-py3-none-any.whl"
    metadata_dir = "ecosystem_demo-1.0.dist-info/"
    with zipfile.ZipFile(wheel, "w") as archive:
        files = {
            "ecosystem_demo/__init__.py": "VALUE = 'installed artifact'\n",
            metadata_dir
            + "METADATA": "Metadata-Version: 2.1\nName: ecosystem-demo\nVersion: 1.0\n",
            metadata_dir
            + "WHEEL": "Wheel-Version: 1.0\nGenerator: fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        }
        for name, contents in files.items():
            archive.writestr(name, contents)
        archive.writestr(
            metadata_dir + "RECORD",
            "".join(f"{name},,\n" for name in [*files, metadata_dir + "RECORD"]),
        )
    env = runner.clean_environment(tmp_path)
    subprocess.run(
        [sys.executable, "-I", "-m", "venv", str(tmp_path / "fresh")],
        check=True,
        env=env,
        timeout=120,
    )
    python = str(tmp_path / "fresh/bin/python")
    subprocess.run(
        [
            python,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "install",
            "--no-index",
            "--no-deps",
            str(wheel),
        ],
        check=True,
        env=env,
        capture_output=True,
        timeout=60,
    )
    (tmp_path / "ecosystem_demo.py").write_text("raise RuntimeError('checkout shadow')")
    probe = subprocess.run(
        [
            python,
            "-I",
            "-c",
            "import ecosystem_demo; assert ecosystem_demo.VALUE == 'installed artifact'; print(ecosystem_demo.__file__)",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert probe.returncode == 0, probe.stderr
    assert str(tmp_path / "fresh") in probe.stdout
