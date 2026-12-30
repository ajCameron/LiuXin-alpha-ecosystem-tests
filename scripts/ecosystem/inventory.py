"""Validate the reviewed inventory against known repository package manifests."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def project_facts(project: dict) -> dict:
    return {
        "dependencies": project.get("dependencies", []),
        "optional_dependencies": project.get("optional-dependencies", {}),
        "requires_python": project.get("requires-python", ""),
        "entry_points": project.get("entry-points", {}),
    }


def discover(root: Path, repositories: dict) -> dict:
    """Read package facts without importing or building project code."""
    found = {}
    for repository, settings in repositories.items():
        directory = root / repository
        if not directory.is_dir():
            raise ValueError(f"Missing inventory checkout: {directory}")
        for pattern in settings["patterns"]:
            for path in sorted(directory.glob(pattern)):
                project = tomllib.loads(path.read_text(encoding="utf-8"))["project"]
                name = canonical(project["name"])
                facts = {
                    "repository": repository,
                    "project": str(path.parent.relative_to(directory)),
                    "extras": sorted(project.get("optional-dependencies", {})),
                    "requires_python": project.get("requires-python", ""),
                    "entry_points": project.get("entry-points", {}),
                    "dependencies": project.get("dependencies", []),
                    "optional_dependencies": project.get("optional-dependencies", {}),
                }
                if name in found:
                    raise ValueError(f"Duplicate distribution {name}: {path}")
                found[name] = facts
    return found


def audit(manifest: dict, root: Path) -> list[str]:
    actual = discover(root, manifest["repositories"])
    reviewed = {row["name"]: row for row in manifest["packages"]}
    errors = [
        f"Unreviewed distribution: {name}"
        for name in sorted(actual.keys() - reviewed.keys())
    ]
    errors += [
        f"Missing distribution: {name}"
        for name in sorted(reviewed.keys() - actual.keys())
    ]
    for name in sorted(actual.keys() & reviewed.keys()):
        for field, value in actual[name].items():
            expected = reviewed[name][field]
            if field == "extras":
                expected = sorted(
                    reviewed[name]["extras"] + reviewed[name]["excluded_extras"]
                )
            if value != expected:
                errors.append(f"{name}: inventory drift in {field}")
    return errors


def candidate_repositories(manifest: dict) -> set[str]:
    """Return repositories permitted in the public candidate preparation path."""
    settings = manifest.get("repositories", {})
    return {
        package["repository"]
        for package in manifest["packages"]
        if settings.get(package["repository"], {}).get("publication", "public")
        == "public"
    }


def validate(manifest: dict) -> None:
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported ecosystem manifest schema")
    for repository, settings in manifest.get("repositories", {}).items():
        if settings.get("publication", "public") not in ("public", "private"):
            raise ValueError(f"Invalid publication policy for {repository}")
    names = [row["name"] for row in manifest["packages"]]
    if len(set(names)) != len(names) or any(canonical(name) != name for name in names):
        raise ValueError("Distribution names must be unique and normalized")
    suites = {suite["id"]: suite for suite in manifest["suites"]}
    if len(suites) != len(manifest["suites"]):
        raise ValueError("Duplicate suite ID")
    for package in manifest["packages"]:
        if package["environment"] not in manifest["environments"]:
            raise ValueError(f"Unknown environment for {package['name']}")
        if not package["suites"] or not set(package["suites"]) <= suites.keys():
            raise ValueError(f"Missing suite coverage for {package['name']}")
        if set(package["extras"]) & set(package["excluded_extras"]):
            raise ValueError(f"Conflicting extras for {package['name']}")
    for suite in suites.values():
        if suite["package"] not in names or not suite["paths"]:
            raise ValueError(f"Invalid suite: {suite['id']}")
        for path in [
            *suite["paths"],
            *suite.get("required_files", []),
            suite.get("subdirectory", "."),
            *suite.get("fixture_environment", {}).values(),
        ]:
            if Path(path).is_absolute() or ".." in Path(path).parts:
                raise ValueError(f"Suite path escapes its artifact: {path}")
