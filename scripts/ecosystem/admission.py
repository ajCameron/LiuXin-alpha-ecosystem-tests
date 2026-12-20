"""Check retained release archives before publishing a candidate ecosystem."""

from __future__ import annotations

import argparse
import json
import re
import tarfile
import tomllib
from configparser import ConfigParser
from configparser import Error as ConfigError
from email.parser import BytesParser
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags, cpython_tags, platform_tags
from packaging.utils import parse_sdist_filename, parse_wheel_filename

from .inventory import candidate_repositories, canonical, project_facts, validate
from .runner import digest, identity, write_json


def safe_path(name: str) -> str:
    """Require a relative archive member with no escaping components."""
    path = PurePosixPath(name)
    if not name or path.is_absolute() or ".." in path.parts or "\\" in name:
        raise ValueError(f"Unsafe archive member: {name}")
    return str(path)


def source_files(path: Path) -> dict[str, bytes]:
    """Read a single-root sdist without following links or extracting files."""
    files = {}
    roots = set()
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            name = safe_path(member.name)
            parts = PurePosixPath(name).parts
            roots.add(parts[0])
            if not (member.isdir() or member.isfile()):
                raise ValueError(f"Unsupported archive member: {member.name}")
            if member.isfile():
                relative = "/".join(parts[1:])
                if not relative or relative in files:
                    raise ValueError(f"Duplicate or root-level sdist file: {name}")
                stream = archive.extractfile(member)
                assert stream is not None
                files[relative] = stream.read()
    if len(roots) != 1:
        raise ValueError("Expected one source archive root")
    return files


def require_files(files: dict, required: list[str], suite: str) -> None:
    for name in required:
        name = safe_path(name).removeprefix("./").rstrip("/")
        if (
            name != "."
            and name not in files
            and not any(item.startswith(name + "/") for item in files)
        ):
            raise ValueError(f"{suite}: missing archive fixture or suite path: {name}")


def check_package(package: dict, candidate: dict, manifest: dict, directory: Path):
    """Validate one wheel/sdist pair and return hashes of the admitted bytes."""
    name, version = package["name"], candidate["version"]
    wheels = sorted(directory.glob("*.whl"))
    sdists = sorted(directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise ValueError("Expected exactly one wheel and one .tar.gz sdist")
    wheel, sdist = wheels[0], sdists[0]
    wheel_name, wheel_version, _, tags = parse_wheel_filename(wheel.name)
    source_name, source_version = parse_sdist_filename(sdist.name)
    if any(
        canonical(n) != name or str(v) != version
        for n, v in ((wheel_name, wheel_version), (source_name, source_version))
    ):
        raise ValueError("Archive identity differs from candidate")
    python = manifest["environments"][package["environment"]]["python"]
    version_tuple = tuple(map(int, python.split(".")[:2]))
    platforms = [p for p in platform_tags() if p.endswith("_x86_64")]
    supported = set(cpython_tags(version_tuple, platforms=platforms))
    supported.update(
        compatible_tags(
            version_tuple,
            interpreter="cp" + python.replace(".", ""),
            platforms=platforms,
        )
    )
    compatible = bool(tags & supported)
    if not compatible:
        raise ValueError(f"No Linux x86_64 / Python {python} compatible wheel tag")
    files = source_files(sdist)
    if "source-provenance.json" in files:
        provenance = json.loads(files["source-provenance.json"])
        if provenance.get("source_commit") != candidate["source_commit"]:
            raise ValueError("Packaged source provenance differs from candidate commit")
        if provenance.get("fixture_revisions", {}) != candidate.get(
            "fixture_revisions", {}
        ):
            raise ValueError("Packaged fixture revisions differ from candidate")
    project = tomllib.loads(files["pyproject.toml"].decode())["project"]
    if canonical(project["name"]) != name or project["version"] != version:
        raise ValueError("Sdist metadata differs from candidate")
    facts = project_facts(project)
    if any(package.get(key) != value for key, value in facts.items()):
        raise ValueError("Sdist declarations differ from reviewed manifest")
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate wheel members")
        for member in names:
            safe_path(member)
        metadata_paths = [n for n in names if n.endswith(".dist-info/METADATA")]
        if len(metadata_paths) != 1:
            raise ValueError("Expected one wheel metadata record")
        metadata = BytesParser().parsebytes(archive.read(metadata_paths[0]))
        if canonical(metadata["Name"]) != name or metadata["Version"] != version:
            raise ValueError("Wheel metadata differs from candidate")
        if SpecifierSet(metadata.get("Requires-Python", "")) != SpecifierSet(
            project.get("requires-python", "")
        ) or not SpecifierSet(metadata.get("Requires-Python", "")).contains(
            python + ".0", prereleases=True
        ):
            raise ValueError("Wheel Python requirement differs or excludes interpreter")
        if set(metadata.get_all("Provides-Extra", [])) != set(
            project.get("optional-dependencies", {})
        ):
            raise ValueError("Wheel optional extras differ from sdist")
        declarations = dict(project.get("entry-points", {}))
        for source, group in (
            ("scripts", "console_scripts"),
            ("gui-scripts", "gui_scripts"),
        ):
            if project.get(source):
                declarations[group] = project[source]
        entry_paths = [n for n in names if n.endswith(".dist-info/entry_points.txt")]
        if len(entry_paths) > 1:
            raise ValueError("Duplicate wheel entry-point metadata")
        parser = ConfigParser(interpolation=None)
        parser.optionxform = str
        if entry_paths:
            parser.read_string(archive.read(entry_paths[0]).decode())
        entries = {
            section: dict(parser.items(section)) for section in parser.sections()
        }
        if entries != declarations:
            raise ValueError("Wheel entry points differ from sdist")
        requirements = [Requirement(r) for r in metadata.get_all("Requires-Dist", [])]
        expected = [Requirement(r) for r in project.get("dependencies", [])]
        # Compare both directions in each installed extra's Linux context.
        for extra in ["", *project.get("optional-dependencies", {})]:
            environment = {
                "extra": extra,
                "python_version": python,
                "python_full_version": python + ".0",
                "sys_platform": "linux",
                "platform_system": "Linux",
                "os_name": "posix",
            }

            def active(rows, environment):
                return {
                    (
                        canonical(r.name),
                        str(r.specifier),
                        tuple(sorted(r.extras)),
                        r.url,
                    )
                    for r in rows
                    if not r.marker or r.marker.evaluate(environment)
                }

            declared = expected + list(
                map(
                    Requirement, project.get("optional-dependencies", {}).get(extra, [])
                )
            )
            if active(requirements, environment) != active(declared, environment):
                raise ValueError(
                    f"Wheel dependencies differ from sdist for extra {extra!r}"
                )
    for suite in manifest["suites"]:
        if suite["package"] != name:
            continue
        if suite.get("source"):
            raise ValueError("External suite bundles require separate admission")
        root = suite.get("subdirectory", ".")
        require_files(
            files,
            [
                str(PurePosixPath(root) / p)
                for p in (
                    suite["paths"]
                    + suite.get("required_files", [])
                    + list(suite.get("fixture_environment", {}).values())
                )
            ],
            suite["id"],
        )
    artifacts = [{"filename": p.name, "sha256": digest(p)} for p in (wheel, sdist)]
    if candidate.get("artifacts") and candidate["artifacts"] != artifacts:
        raise ValueError("Retained artifact hashes differ from candidate record")
    return artifacts


def admit(manifest: dict, candidate: dict, artifacts: Path, repositories=None) -> dict:
    """Accumulate failures; admission never claims a published ecosystem pass."""
    validate(manifest)
    if candidate.get("schema_version") != 1:
        raise ValueError("Unsupported candidate schema")
    if candidate.get("manifest_sha256") != identity(manifest):
        raise ValueError("Candidate manifest fingerprint differs")
    all_repositories = {p["repository"] for p in manifest["packages"]}
    public_repositories = candidate_repositories(manifest)
    selected_repositories = set(repositories) if repositories else public_repositories
    if not selected_repositories <= all_repositories:
        raise ValueError("Unknown candidate repository")
    if not selected_repositories <= public_repositories:
        raise ValueError("Private repositories cannot enter public candidate admission")
    selected = [
        p for p in manifest["packages"] if p["repository"] in selected_repositories
    ]
    packages = candidate.get("packages", {})
    if set(packages) != {p["name"] for p in selected}:
        raise ValueError("Candidate package inventory differs")
    results = []
    for package in selected:
        name = package["name"]
        result = {"name": name, "status": "failed"}
        try:
            row = packages[name]
            if not re.fullmatch(r"[a-f0-9]{40}", row.get("source_commit", "")):
                raise ValueError("Candidate requires an immutable source commit")
            if any(row.get(k) != package[k] for k in ("repository", "project")):
                raise ValueError("Candidate source location differs from inventory")
            result["artifacts"] = check_package(
                package, row, manifest, artifacts / name
            )
            result["status"] = "admitted"
        except (
            ValueError,
            KeyError,
            TypeError,
            OSError,
            tarfile.TarError,
            BadZipFile,
            ConfigError,
        ) as exc:
            result["error"] = str(exc)
        results.append(result)
    return {
        "schema_version": 1,
        "kind": "local-artifact-admission",
        "repositories": sorted(selected_repositories),
        "complete_inventory": selected_repositories == all_repositories,
        "status": "admitted"
        if all(r["status"] == "admitted" for r in results)
        else "failed",
        "manifest_sha256": identity(manifest),
        "candidate_sha256": identity(candidate),
        "packages": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--repository",
        action="append",
        help="Admit only this owning repository; repeatable",
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; preserve previous admission evidence")
    try:
        report = admit(
            json.loads(args.manifest.read_text()),
            json.loads(args.candidate.read_text()),
            args.artifacts,
            args.repository,
        )
    except (ValueError, KeyError, OSError) as exc:
        report = {
            "kind": "local-artifact-admission",
            "status": "failed",
            "error": str(exc),
        }
    write_json(args.output / "report.json", report)
    print(
        f"Local artifact admission: {report['status']}; see {args.output / 'report.json'}"
    )
    return int(report["status"] != "admitted")
