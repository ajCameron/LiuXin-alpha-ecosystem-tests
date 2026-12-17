#!/usr/bin/env python3
"""Require successful pinned evidence for exactly the reviewed release artifacts."""

import argparse
import json
import tomllib
from pathlib import Path

from ecosystem.runner import digest, expected_stages, identity, preflight


def verify(report: dict, manifest: dict, lock: dict, distributions: list[Path]) -> None:
    if report.get("status") != "passed" or report.get("lane") != "pinned":
        raise ValueError("Publication requires a passed pinned ecosystem run")
    if report.get("index") != lock["index"]:
        raise ValueError("Evidence index differs from candidate lock")
    if report.get("manifest_sha256") != identity(manifest) or report.get(
        "lock_sha256"
    ) != identity(lock):
        raise ValueError("Evidence describes a different candidate inventory or lock")
    stages = report.get("stages", [])
    if {s["name"] for s in stages} != expected_stages(manifest) or any(
        s["status"] != "passed" for s in stages
    ):
        raise ValueError(
            "Evidence omits required ecosystem stages or contains failures"
        )
    errors = preflight(manifest, lock, lock["index"])
    if errors:
        raise ValueError("Incomplete candidate lock: " + "; ".join(errors))
    expected = {
        file["filename"]: file["sha256"]
        for row in lock["packages"].values()
        for file in row["artifacts"]
    }
    for path in distributions:
        if expected.get(path.name) != digest(path):
            raise ValueError(f"Publication artifact was not tested: {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--distribution", action="append", default=[], type=Path)
    parser.add_argument(
        "--project",
        type=Path,
        help="Reject a dependency-upgrade PR that does not match the reviewed candidate",
    )
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    lock = json.loads(args.lock.read_text())
    if args.project:
        project = tomllib.loads(args.project.read_text())["project"]
        verify_project(project, manifest, lock)
    verify(
        json.loads(args.report.read_text()),
        manifest,
        lock,
        args.distribution,
    )
    print("Pinned ecosystem evidence matches the candidate")


def verify_project(project, manifest, lock):
    from ecosystem.inventory import canonical, project_facts

    name = canonical(project["name"])
    reviewed = next(p for p in manifest["packages"] if p["name"] == name)
    facts = project_facts(project)
    if lock["packages"][name]["version"] != project["version"] or any(
        reviewed.get(key) != value for key, value in facts.items()
    ):
        raise ValueError(
            f"{name}: project upgrade differs from the tested release set; publish and review a matching candidate"
        )


if __name__ == "__main__":
    main()
