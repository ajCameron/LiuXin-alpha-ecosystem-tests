"""Resolve index artifacts, install isolated environments, and retain test evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import tarfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

from liuxin_testing import Run, run_process
from packaging.specifiers import SpecifierSet
from packaging.utils import parse_sdist_filename, parse_wheel_filename
from packaging.version import InvalidVersion, Version

from .inventory import audit, candidate_repositories, canonical, validate

ROOT = Path(__file__).resolve().parents[2]
INDEXES = {"testpypi": "https://test.pypi.org", "pypi": "https://pypi.org"}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def expected_stages(manifest: dict) -> set[str]:
    return (
        {f"create-{name}" for name in manifest["environments"]}
        | {f"artifact-{p['name']}" for p in manifest["packages"]}
        | {f"install-{name}" for name in manifest["environments"]}
        | {f"suite-{s['id']}" for s in manifest["suites"]}
        | {"ecosystem-integration"}
    )


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def fetch(url: str) -> bytes:
    """Bound transient retries; TLS verification remains enabled."""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504}:
                raise
            if attempt == 2:
                raise
        except urllib.error.URLError, TimeoutError:
            if attempt == 2:
                raise
        time.sleep(attempt + 1)
    raise RuntimeError(f"Download failed: {url}")


def artifact(row: dict) -> dict:
    return {
        "filename": row["filename"],
        "url": row["url"],
        "sha256": row["digests"]["sha256"],
    }


def dependency_artifact(item: dict) -> dict:
    info = item["download_info"]
    return {
        "name": canonical(item["metadata"]["name"]),
        "version": item["metadata"]["version"],
        "url": info["url"],
        "filename": Path(urllib.parse.urlsplit(info["url"]).path).name,
        "sha256": info["archive_info"]["hashes"]["sha256"],
    }


def choose_release(
    name: str, data: dict, tags: list[str], python: str, prereleases: bool
) -> tuple[str, list[dict]]:
    """Choose newest interpreter-compatible release BEFORE resolving dependencies."""
    versions = []
    for version, files in data["releases"].items():
        try:
            parsed = Version(version)
        except InvalidVersion:
            continue
        if (parsed.is_prerelease or parsed.is_devrelease) and not prereleases:
            continue
        eligible = [
            f
            for f in files
            if not f.get("yanked")
            and SpecifierSet(f.get("requires_python") or "").contains(
                python, prereleases=True
            )
        ]
        if eligible:
            versions.append((parsed, version, eligible))
    if not versions:
        raise ValueError(f"{name}: no eligible published release for Python {python}")
    _, version, files = max(versions, key=lambda row: row[0])
    wheels = []
    for file in files:
        if file["packagetype"] != "bdist_wheel":
            continue
        wheel_name, _, _, wheel_tags = parse_wheel_filename(file["filename"])
        if canonical(wheel_name) != name:
            raise ValueError(f"Unexpected distribution filename: {file['filename']}")
        ranks = [tags.index(str(tag)) for tag in wheel_tags if str(tag) in tags]
        if ranks:
            wheels.append((min(ranks), file["filename"], file))
    sdists = [
        f
        for f in files
        if f["packagetype"] == "sdist" and f["filename"].endswith(".tar.gz")
    ]
    if not wheels or len(sdists) != 1:
        raise ValueError(
            f"{name}=={version}: requires a compatible wheel and one .tar.gz sdist"
        )
    return version, [
        artifact(min(wheels, key=lambda row: row[:2])[2]),
        artifact(sdists[0]),
    ]


def check_artifact(row: dict, index: str | None = None) -> None:
    name = row["filename"]
    if Path(name).name != name or not name or "\\" in name:
        raise ValueError("Unsafe artifact filename")
    if len(row["sha256"]) != 64 or any(
        c not in "0123456789abcdef" for c in row["sha256"]
    ):
        raise ValueError(f"Missing SHA256: {name}")
    url = urllib.parse.urlsplit(row["url"])
    if url.scheme != "https" or url.username or url.password:
        raise ValueError(f"Expected HTTPS artifact URL: {name}")
    if index:
        expected = (
            "test-files.pythonhosted.org"
            if index == "testpypi"
            else "files.pythonhosted.org"
        )
        if url.hostname != expected:
            raise ValueError(f"Wrong index origin for {name}: {url.hostname}")


def download(row: dict, destination: Path, index: str | None = None) -> Path:
    check_artifact(row, index)
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / row["filename"]
    path.write_bytes(fetch(row["url"]))
    if digest(path) != row["sha256"]:
        path.unlink()
        raise ValueError(f"Artifact hash mismatch: {row['filename']}")
    return path


def unpack(archive: Path, destination: Path) -> Path:
    destination.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as source:
        # Reject links as well as traversal; fixtures must be self-contained.
        for member in source.getmembers():
            if (
                member.issym()
                or member.islnk()
                or not (member.isfile() or member.isdir())
            ):
                raise ValueError(f"Unsupported archive member: {member.name}")
            if (
                not (destination / member.name)
                .resolve()
                .is_relative_to(destination.resolve())
            ):
                raise ValueError(f"Archive traversal: {member.name}")
        source.extractall(destination, filter="data")
    children = list(destination.iterdir())
    if len(children) != 1 or not children[0].is_dir():
        raise ValueError("Expected one source archive root")
    return children[0]


def clean_environment(work: Path) -> dict:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PYTHON", "PIP_", "LIUXIN_"))
        and key not in {"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "SOURCE_DATE_EPOCH"}
    }
    for name in (
        "LIUXIN_TEST_POSTGRES_URL",
        "LIUXIN_TEST_QBITTORRENT",
        "LIUXIN_UNRAR",
        "LIUXIN_TEST_JAVA",
        "LIUXIN_TEST_EPUBCHECK_JAR",
        "LIUXIN_TEST_EPUBSANA",
        "LIUXIN_TEST_EPUBVERI",
        "LIUXIN_TEST_KEPUBVERTO",
        "LIUXIN_TEST_LT_JAR",
    ):
        if name in os.environ:
            env[name] = os.environ[name]
    env.update(
        {
            "PYTHONNOUSERSITE": "1",
            "PIP_CONFIG_FILE": os.devnull,
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "LIUXIN_INSTALLED_ECOSYSTEM": "1",
        }
    )
    # Reuse the installed compiler, but give Cargo its own registry/build state.
    env["RUSTUP_HOME"] = os.environ.get("RUSTUP_HOME", str(Path.home() / ".rustup"))
    env["CARGO_HOME"] = str(work / "state" / "cargo")
    for key in (
        "HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "LIUXIN_BASE_DIR",
        "LIUXIN_CONFIG_DIR",
        "LIUXIN_DATA_DIR",
        "LIUXIN_CACHE_DIR",
        "LIUXIN_PREFS_DIR",
        "LIUXIN_SCRATCH_DIR",
        "HYPOTHESIS_STORAGE_DIRECTORY",
        "TMPDIR",
        "TMP",
        "TEMP",
    ):
        directory = work / "state" / key.lower()
        directory.mkdir(parents=True, exist_ok=True)
        env[key] = str(directory)
    for name in (
        "LIUXIN_TEST_ROOT",
        "LIUXIN_TEST_RUN_ID",
        "LIUXIN_TEST_SCRATCH",
        "LIUXIN_TEST_BACKING_VOLUME",
    ):
        if name in os.environ:
            env[name] = os.environ[name]
    return env


def command(
    args: list[str], cwd: Path, env: dict, log: Path, timeout: int = 7200
) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as output:
        output.write("Supervised command output\n")
        output.flush()
        result = run_process(
            args,
            cwd=cwd,
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        code = result.returncode
    if code:
        raise RuntimeError(f"Command exited {code}; see {log.name}")


def preflight(manifest: dict, lock: dict, index: str) -> list[str]:
    errors = []
    if lock.get("schema_version") != 1 or lock.get("index") != index:
        errors.append("Lock schema/index mismatch")
    if lock.get("manifest_sha256") != identity(manifest):
        errors.append(
            "Lock does not describe this inventory; resolve and test a new candidate"
        )
    packages = lock.get("packages", {})
    if set(packages) != {p["name"] for p in manifest["packages"]}:
        errors.append("Lock package inventory differs from manifest")
    for name, row in packages.items():
        files = row.get("artifacts", [])
        if not row.get("version") or len(files) != 2:
            errors.append(f"{name}: published wheel/sdist hashes not recorded")
            continue
        if (
            sum(f["filename"].endswith(".whl") for f in files) != 1
            or sum(f["filename"].endswith(".tar.gz") for f in files) != 1
        ):
            errors.append(f"{name}: expected wheel and sdist")
        for file in files:
            try:
                check_artifact(file, index)
            except ValueError as exc:
                errors.append(str(exc))
    for name in manifest["environments"]:
        if not lock.get("dependencies", {}).get(name):
            errors.append(f"{name}: resolved dependency hashes not recorded")
        for dependency in lock.get("dependencies", {}).get(name, []):
            try:
                check_artifact(dependency, "pypi")
                if dependency["filename"].endswith(".whl"):
                    distribution, version, _, _ = parse_wheel_filename(
                        dependency["filename"]
                    )
                else:
                    distribution, version = parse_sdist_filename(dependency["filename"])
                    built = dependency.get("built_wheel", {})
                    if not built.get("filename") or len(built.get("sha256", "")) != 64:
                        raise ValueError("Source dependency lacks a tested build hash")
                if (
                    canonical(distribution) != dependency["name"]
                    or str(version) != dependency["version"]
                ):
                    raise ValueError("Dependency wheel identity differs from lock")
                if dependency["name"].startswith("liuxin"):
                    raise ValueError(
                        "Ecosystem distributions cannot come from dependency fallback"
                    )
            except (ValueError, KeyError) as exc:
                errors.append(f"{name}: invalid dependency lock: {exc}")
        if manifest["environments"][name].get("build_requirements") and not lock.get(
            "build_dependencies", {}
        ).get(name):
            errors.append(f"{name}: locked dependency build tools not recorded")
        dependencies = {
            d["name"]: d for d in lock.get("dependencies", {}).get(name, [])
        }
        for tool in lock.get("build_dependencies", {}).get(name, []):
            try:
                check_artifact(tool, "pypi")
                parse_wheel_filename(tool["filename"])
                if tool != dependencies.get(tool["name"]):
                    raise ValueError(
                        "Build tool differs from the resolved environment lock"
                    )
            except (ValueError, KeyError) as exc:
                errors.append(f"{name}: invalid build tool lock: {exc}")
    return errors


class Runner:
    def __init__(self, args, manifest: dict, lock: dict):
        self.args, self.manifest, self.lock = args, manifest, lock
        self.output = args.output.resolve()
        self.report = {
            "schema_version": 1,
            "status": "incomplete",
            "lane": args.lane,
            "index": args.index,
            "manifest_sha256": identity(manifest),
            "stages": [],
            "coverage_gaps": [],
            "enforcement": "Repository rules and publisher adoption must be configured separately",
        }
        self.envs, self.sources, self.wheels = {}, {}, {}

    def stage(self, name, action):
        started = time.monotonic()
        try:
            action()
            row = {"name": name, "status": "passed"}
        except Exception as exc:
            row = {"name": name, "status": "failed", "error": str(exc)}
        row["seconds"] = round(time.monotonic() - started, 2)
        self.report["stages"].append(row)
        write_json(self.output / "report.json", self.report)
        write_json(self.output / "resolved-lock.json", self.lock)
        print(
            f"{name}: {row['status']}"
            + (f" — {row['error']}" if "error" in row else ""),
            flush=True,
        )
        return row["status"] == "passed"

    def create_environment(self, name, specification):
        executable = self.args.worker_python if name == "worker" else self.args.python
        directory = self.work / name
        command(
            [executable, "-I", "-m", "venv", str(directory)],
            self.work,
            self.env,
            self.output / f"{name}-venv.log",
            180,
        )
        python = str(directory / "bin/python")
        probe = subprocess.check_output(
            [
                python,
                "-I",
                "-c",
                "import json,sys,sysconfig; from pip._vendor.packaging.tags import sys_tags; "
                "print(json.dumps({'python': '.'.join(map(str,sys.version_info[:3])), 'site':sysconfig.get_path('purelib'), 'tags':[str(t) for t in sys_tags()]}))",
            ],
            cwd=self.work,
            env=self.env,
            text=True,
            timeout=60,
        )
        facts = json.loads(probe)
        if not facts["python"].startswith(specification["python"] + "."):
            raise ValueError(
                f"{name}: requires Python {specification['python']}, got {facts['python']}"
            )
        helper = os.environ.get("LIUXIN_TESTING_WHEEL")
        if not helper or not Path(helper).is_file():
            raise ValueError("Set LIUXIN_TESTING_WHEEL to the pinned helper wheel")
        command(
            [python, "-I", "-m", "pip", "install", helper],
            self.work,
            self.env,
            self.output / f"{name}-testing-helper.log",
            180,
        )
        self.envs[name] = {"executable": python, **facts}
        write_json(self.output / f"{name}-interpreter.json", facts)

    def resolve(self, package):
        name = package["name"]
        facts = self.envs[package["environment"]]
        data = json.loads(fetch(f"{INDEXES[self.args.index]}/pypi/{name}/json"))
        if self.args.lane == "latest" or self.args.resolve_lock:
            if self.args.lane == "pinned":
                requested = self.lock["packages"][name]["version"]
                data = {"releases": {requested: data["releases"].get(requested, [])}}
            version, files = choose_release(
                name,
                data,
                facts["tags"],
                facts["python"],
                self.args.index == "testpypi" or self.args.lane == "pinned",
            )
            self.lock["packages"][name] = {"version": version, "artifacts": files}
        else:
            row = self.lock["packages"][name]
            published = data["releases"].get(row["version"], [])
            if self.args.reindex:
                relocated = []
                for file in row["artifacts"]:
                    matching = [
                        candidate
                        for candidate in published
                        if not candidate.get("yanked")
                        and candidate["filename"] == file["filename"]
                        and candidate["digests"]["sha256"] == file["sha256"]
                    ]
                    if len(matching) != 1:
                        raise ValueError(
                            f"{name}: destination index does not contain the tested artifact bytes"
                        )
                    relocated.append(artifact(matching[0]))
                row["artifacts"] = relocated
            for file in row["artifacts"]:
                if not any(
                    not candidate.get("yanked") and artifact(candidate) == file
                    for candidate in published
                ):
                    raise ValueError(
                        f"{name}: pinned artifact missing, yanked or changed"
                    )
        for file in self.lock["packages"][name]["artifacts"]:
            path = download(file, self.work / "artifacts" / name, self.args.index)
            if path.suffix == ".whl":
                wheel_name, version, _, tags = parse_wheel_filename(path.name)
                if (
                    canonical(wheel_name) != name
                    or str(version) != self.lock["packages"][name]["version"]
                ):
                    raise ValueError(f"Wheel identity differs: {path.name}")
                if not {str(t) for t in tags} & set(facts["tags"]):
                    raise ValueError(f"Incompatible pinned wheel: {path.name}")
                with ZipFile(path) as archive:
                    metadata_files = [
                        n
                        for n in archive.namelist()
                        if n.endswith(".dist-info/METADATA")
                    ]
                    if len(metadata_files) != 1:
                        raise ValueError(f"Invalid wheel metadata: {path.name}")
                    metadata = BytesParser().parsebytes(archive.read(metadata_files[0]))
                    if set(metadata.get_all("Provides-Extra", [])) != set(
                        package["extras"] + package["excluded_extras"]
                    ):
                        raise ValueError(
                            f"{name}: published optional extras differ from reviewed inventory"
                        )
                self.wheels[name] = path
            else:
                self.sources[name] = unpack(path, self.work / "sources" / name)
                project = tomllib.loads(
                    (self.sources[name] / "pyproject.toml").read_text()
                )["project"]
                if (
                    canonical(project["name"]) != name
                    or project["version"] != self.lock["packages"][name]["version"]
                ):
                    raise ValueError(
                        f"{name}: sdist project identity differs from the wheel"
                    )
                if self.args.lane == "pinned":
                    from .inventory import project_facts

                    facts = project_facts(project)
                    if any(package.get(key) != value for key, value in facts.items()):
                        raise ValueError(
                            f"{name}: published project declarations differ from the reviewed pinned candidate"
                        )

    def build_tools(self, name):
        requirements = self.manifest["environments"][name].get("build_requirements", [])
        if not requirements:
            return {}
        python = self.envs[name]["executable"]
        if self.args.lane == "latest" or self.args.resolve_lock:
            report = self.output / f"{name}-build-resolution.json"
            command(
                [
                    python,
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "install",
                    "--dry-run",
                    "--ignore-installed",
                    "--only-binary=:all:",
                    "--index-url",
                    INDEXES["pypi"] + "/simple",
                    "--report",
                    str(report),
                    *requirements,
                ],
                self.work,
                self.env,
                self.output / f"{name}-build-resolve.log",
            )
            rows = [
                dependency_artifact(item)
                for item in json.loads(report.read_text())["install"]
            ]
            self.lock.setdefault("build_dependencies", {})[name] = rows
        rows = self.lock["build_dependencies"][name]
        paths = {
            row["name"]: download(row, self.work / "build-tools" / name, "pypi")
            for row in rows
        }
        command(
            [
                python,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-index",
                "--no-deps",
                *map(str, paths.values()),
            ],
            self.work,
            self.env,
            self.output / f"{name}-build-tools.log",
        )
        return paths

    def dependency_wheel(self, name, item, path):
        if path.suffix == ".whl":
            return path
        wheel_dir = self.output / "built-wheels" / name / item["name"]
        wheel_dir.mkdir(parents=True)
        command(
            [
                self.envs[name]["executable"],
                "-I",
                "-m",
                "pip",
                "--isolated",
                "wheel",
                "--no-index",
                "--no-deps",
                "--no-build-isolation",
                "--wheel-dir",
                str(wheel_dir),
                str(path),
            ],
            self.work,
            self.env | {"SOURCE_DATE_EPOCH": "315532800"},
            self.output / f"{name}-build-{item['name']}.log",
        )
        wheels = list(wheel_dir.glob("*.whl"))
        if len(wheels) != 1:
            raise ValueError(f"Expected one dependency build: {item['name']}")
        built = {"filename": wheels[0].name, "sha256": digest(wheels[0])}
        if self.args.lane == "latest" or self.args.resolve_lock:
            item["built_wheel"] = built
        elif item.get("built_wheel") != built:
            raise ValueError(
                f"Dependency build differs from tested lock: {item['name']}"
            )
        return wheels[0]

    def install(self, name):
        facts = self.envs[name]
        build_paths = self.build_tools(name)
        members = self.manifest["environments"][name].get("packages")
        packages = (
            [p for p in self.manifest["packages"] if p["name"] in members]
            if members is not None
            else [p for p in self.manifest["packages"] if p["environment"] == name]
        )
        if self.args.lane == "latest" or self.args.resolve_lock:
            requirements = self.work / f"{name}-requirements.txt"
            lines = list(self.manifest["environments"][name]["test_requirements"])
            lines += [
                f"{distribution} @ {path.as_uri()}"
                for distribution, path in build_paths.items()
            ]
            for p in packages:
                extras = "[" + ",".join(p["extras"]) + "]" if p["extras"] else ""
                lines.append(f"{p['name']}{extras} @ {self.wheels[p['name']].as_uri()}")
            requirements.write_text("\n".join(lines) + "\n", encoding="utf-8")
            report = self.output / f"{name}-resolution.json"
            command(
                [
                    facts["executable"],
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "install",
                    "--dry-run",
                    "--ignore-installed",
                    "--no-build-isolation",
                    "--prefer-binary",
                    "--index-url",
                    INDEXES["pypi"] + "/simple",
                    "--report",
                    str(report),
                    "-r",
                    str(requirements),
                ],
                self.work,
                self.env,
                self.output / f"{name}-resolve.log",
            )
            dependencies = []
            known = {p["name"] for p in self.manifest["packages"]}
            for item in json.loads(report.read_text())["install"]:
                distribution = canonical(item["metadata"]["name"])
                if distribution in known:
                    continue
                if distribution.startswith("liuxin"):
                    raise ValueError(f"Unreviewed ecosystem dependency: {distribution}")
                build = next(
                    (
                        row
                        for row in self.lock.get("build_dependencies", {}).get(name, [])
                        if row["name"] == distribution
                    ),
                    None,
                )
                dependencies.append(dict(build) if build else dependency_artifact(item))
            self.lock["dependencies"][name] = dependencies
        files = [self.wheels[p["name"]] for p in packages]
        for item in self.lock["dependencies"][name]:
            path = download(item, self.work / "dependencies" / name, "pypi")
            files.append(self.dependency_wheel(name, item, path))
        command(
            [
                facts["executable"],
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-index",
                "--no-deps",
                *map(str, files),
            ],
            self.work,
            self.env,
            self.output / f"{name}-install.log",
        )
        command(
            [facts["executable"], "-I", "-m", "pip", "check"],
            self.work,
            self.env,
            self.output / f"{name}-pip-check.log",
        )
        command(
            [facts["executable"], "-I", "-m", "pip", "freeze", "--all"],
            self.work,
            self.env,
            self.output / f"{name}-freeze.log",
        )
        verification = self.work / f"{name}-installed.json"
        versions = {
            p["name"]: self.lock["packages"][p["name"]]["version"] for p in packages
        }
        versions.update(
            {d["name"]: d["version"] for d in self.lock["dependencies"][name]}
        )
        write_json(verification, {"versions": versions, "packages": packages})
        command(
            [
                facts["executable"],
                "-I",
                str(Path(__file__).with_name("installed_check.py")),
                str(verification),
            ],
            self.work,
            self.env,
            self.output / f"{name}-installed.log",
        )
        site = Path(facts["site"])
        shutil.copyfile(
            Path(__file__).with_name("import_guard.py"),
            site / "_liuxin_ecosystem_guard.py",
        )
        write_json(
            site / "_liuxin_ecosystem_guard.json",
            {
                "prefixes": sorted(
                    {
                        prefix
                        for p in self.manifest["packages"]
                        for prefix in p["imports"]
                    }
                )
            },
        )
        (site / "liuxin_ecosystem_guard.pth").write_text(
            "import _liuxin_ecosystem_guard; _liuxin_ecosystem_guard.activate()\n"
        )
        if name == "sdk":
            command(
                [
                    facts["executable"],
                    "-I",
                    "-c",
                    "import importlib.util; assert importlib.util.find_spec('LiuXin_alpha') is None",
                ],
                self.work,
                self.env,
                self.output / "sdk-independence.log",
            )

    def suite(self, specification):
        name = specification["id"]
        source = self.sources[specification["package"]]
        if specification.get("source"):
            archive = download(
                specification["source"], self.work / "suite-artifacts" / name
            )
            source = unpack(archive, self.work / "suite-sources" / name)
        source = source / specification.get("subdirectory", ".")
        for path in specification["paths"] + specification.get("required_files", []):
            if not (source / path).exists():
                raise ValueError(
                    f"{name}: suite/fixture missing from published sdist: {path}; publish it or record an immutable source bundle"
                )
        environment = specification["environment"]
        facts = self.envs[environment]
        settings = {
            **specification,
            "suite_root": str(source),
            "site": facts["site"],
            "prefixes": sorted(
                {prefix for p in self.manifest["packages"] for prefix in p["imports"]}
            ),
            "evidence": str(self.output / f"{name}-tests.json"),
            "junit": str(self.output / f"{name}-junit.xml"),
        }
        config = self.work / f"{name}-suite.json"
        write_json(config, settings)
        suite_env = dict(self.env)
        suite_env["PATH"] = (
            str(Path(facts["executable"]).parent)
            + os.pathsep
            + suite_env.get("PATH", "")
        )
        if "worker" in self.envs:
            suite_env["LIUXIN_TEST_NATIVE_PYTHON"] = self.envs["worker"]["executable"]
        suite_env["LIUXIN_PROVIDER_INSTALLED_PYTHON"] = self.envs["host"]["executable"]
        suite_env["LIUXIN_PLUGIN_INSTALLED_PYTHON"] = self.envs["host"]["executable"]
        if suite_env.get("LIUXIN_UNRAR"):
            suite_env["PATH"] = (
                str(Path(suite_env["LIUXIN_UNRAR"]).parent)
                + os.pathsep
                + suite_env["PATH"]
            )
        for key, value in specification.get("fixture_environment", {}).items():
            suite_env[key] = str(source / value)
        if specification.get("command"):
            suite_env["PYO3_PYTHON"] = facts["executable"]
            suite_env["CARGO_TARGET_DIR"] = str(self.work / "cargo-target" / name)
            command(
                specification["command"],
                source,
                suite_env,
                self.output / f"{name}-suite.log",
                specification.get("timeout", 7200),
            )
            return
        try:
            command(
                [
                    facts["executable"],
                    "-I",
                    "-B",
                    str(Path(__file__).with_name("pytest_guard.py")),
                    str(config),
                ],
                self.work,
                suite_env,
                self.output / f"{name}-suite.log",
                specification.get("timeout", 7200),
            )
        finally:
            evidence = Path(settings["evidence"])
            if evidence.exists():
                self.report["coverage_gaps"].extend(
                    json.loads(evidence.read_text())["coverage_gaps"]
                )

    def probes(self):
        config = self.work / "probe.json"
        write_json(
            config,
            {
                "manifest": self.manifest,
                "lock": self.lock,
                "environments": self.envs,
                "output": str(self.output / "integration.json"),
            },
        )
        command(
            [
                self.envs["host"]["executable"],
                "-I",
                str(Path(__file__).with_name("probe.py")),
                str(config),
            ],
            self.work,
            self.env,
            self.output / "integration.log",
        )

    def run(self) -> int:
        self.output.mkdir(parents=True, exist_ok=False)
        try:
            with Run() as owned:
                directory = str(owned.scratch)
                self.work = Path(directory)
                self.env = clean_environment(self.work)
                created = [
                    self.stage(
                        f"create-{name}",
                        lambda n=name, s=spec: self.create_environment(n, s),
                    )
                    for name, spec in self.manifest["environments"].items()
                ]
                if all(created):
                    resolved = [
                        self.stage(f"artifact-{p['name']}", lambda p=p: self.resolve(p))
                        for p in self.manifest["packages"]
                    ]
                    if all(resolved):
                        installed = [
                            self.stage(
                                f"install-{name}", lambda n=name: self.install(n)
                            )
                            for name in self.envs
                        ]
                        if all(installed):
                            self.stage("ecosystem-integration", self.probes)
                            for spec in self.manifest["suites"]:
                                self.stage(
                                    f"suite-{spec['id']}", lambda s=spec: self.suite(s)
                                )
                complete = {
                    s["name"] for s in self.report["stages"]
                } == expected_stages(self.manifest)
                self.report["status"] = (
                    "passed"
                    if complete
                    and all(s["status"] == "passed" for s in self.report["stages"])
                    else "failed"
                )
                if self.report["status"] == "passed":
                    self.lock.pop("readiness_note", None)
        finally:
            self.report["lock_sha256"] = identity(self.lock)
            self.report["unrun_stages"] = sorted(
                expected_stages(self.manifest)
                - {s["name"] for s in self.report["stages"]}
            )
            self.report["packages"] = [
                {
                    "name": p["name"],
                    "environment": p["environment"],
                    "extras": p["extras"],
                    "suites": p["suites"],
                    "version": self.lock["packages"].get(p["name"], {}).get("version"),
                }
                for p in self.manifest["packages"]
            ]
            write_json(self.output / "resolved-lock.json", self.lock)
            write_json(self.output / "report.json", self.report)
            lines = [
                f"Controlled ecosystem: {self.report['status']}",
                f"Lane: {self.args.lane}; index: {self.args.index}",
                f"Coverage gaps: {len(self.report['coverage_gaps'])}",
                "",
            ]
            lines += [
                f"- {s['name']}: {s['status']}"
                + (f" — {s['error']}" if "error" in s else "")
                for s in self.report["stages"]
            ]
            lines += [
                f"- {name}: not run (prerequisite failed)"
                for name in self.report["unrun_stages"]
            ]
            (self.output / "summary.md").write_text(
                "\n".join(lines) + "\n", encoding="utf-8"
            )
        return 0 if self.report["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", choices=INDEXES, default="testpypi")
    parser.add_argument("--lane", choices=("pinned", "latest"), default="pinned")
    parser.add_argument(
        "--manifest", type=Path, default=ROOT / "ecosystem/manifest.json"
    )
    parser.add_argument("--lock", type=Path, default=ROOT / "ecosystem/baseline.json")
    parser.add_argument("--output", type=Path, default=Path("ecosystem-results"))
    parser.add_argument("--python", default="python3.14")
    parser.add_argument("--worker-python", default="python3.13")
    parser.add_argument("--check-inventory", type=Path, metavar="DEV_ROOT")
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Validate readiness without network or installation",
    )
    parser.add_argument(
        "--resolve-lock",
        action="store_true",
        help="Resolve and test the explicitly pinned candidate versions; emit a new lock without updating the baseline",
    )
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Replay the same pinned artifact bytes from the other index without resolving new dependencies",
    )
    args = parser.parse_args()

    def interrupted(signum, frame):
        raise KeyboardInterrupt(f"Ecosystem run interrupted by signal {signum}")

    signal.signal(signal.SIGTERM, interrupted)
    existed = args.output.exists()
    try:
        return dispatch(args)
    except Exception as exc:
        if not existed:
            args.output.mkdir(parents=True, exist_ok=True)
            report_file = args.output / "report.json"
            report = (
                json.loads(report_file.read_text())
                if report_file.exists()
                else {"schema_version": 1, "lane": args.lane, "index": args.index}
            )
            report["status"] = "incomplete"
            report.setdefault("blockers", []).append(str(exc))
            write_json(report_file, report)
            with (args.output / "summary.md").open("a", encoding="utf-8") as stream:
                stream.write(f"\nRun incomplete: {exc}\n")
        print(f"Ecosystem run incomplete: {exc}")
        return 2


def dispatch(args):
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    validate(manifest)
    if args.check_inventory:
        errors = audit(manifest, args.check_inventory)
        print(
            "\n".join(errors)
            if errors
            else "Ecosystem inventory matches all reviewed repositories"
        )
        return int(bool(errors))
    lock = (
        json.loads(args.lock.read_text(encoding="utf-8"))
        if args.lane == "pinned"
        else {
            "schema_version": 1,
            "index": args.index,
            "manifest_sha256": identity(manifest),
            "packages": {},
            "dependencies": {},
        }
    )
    if args.reindex and (args.lane != "pinned" or args.resolve_lock):
        raise ValueError("--reindex requires pinned replay without --resolve-lock")
    errors = (
        preflight(manifest, lock, lock["index"] if args.reindex else args.index)
        if args.lane == "pinned"
        else []
    )
    if args.reindex and not errors:
        lock["index"] = args.index
    if args.resolve_lock and args.lane == "pinned":
        errors = []
        if lock.get("index") != args.index or set(lock.get("packages", {})) != {
            p["name"] for p in manifest["packages"]
        }:
            errors.append("Candidate index or package inventory differs from manifest")
        if any(not p.get("version") for p in lock.get("packages", {}).values()):
            errors.append("Every candidate requires an explicit version")
        lock["manifest_sha256"] = identity(manifest)
        lock["dependencies"] = {}
    private = {p["repository"] for p in manifest["packages"]} - candidate_repositories(
        manifest
    )
    if private:
        errors.append(
            "Private repositories prevent a complete public baseline: "
            + ", ".join(sorted(private))
        )
    if errors or args.preflight:
        args.output.mkdir(parents=True, exist_ok=False)
        write_json(
            args.output / "report.json",
            {
                "schema_version": 1,
                "status": "incomplete" if errors else "ready-to-resolve",
                "lane": args.lane,
                "index": args.index,
                "manifest_sha256": identity(manifest),
                "lock_sha256": identity(lock),
                "blockers": errors,
            },
        )
        (args.output / "summary.md").write_text(
            "\n".join(errors) + "\n", encoding="utf-8"
        )
        print(f"{len(errors)} readiness blockers; see {args.output / 'report.json'}")
        return int(bool(errors))
    return Runner(args, manifest, lock).run()
