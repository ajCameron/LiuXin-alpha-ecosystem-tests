#!/usr/bin/env python3
"""Build retained candidates from committed source snapshots, without publishing."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from ecosystem.inventory import candidate_repositories, project_facts, validate
from ecosystem.runner import digest, identity, unpack, write_json


def run(argv, cwd, log):
    environment = os.environ.copy()
    environment["PATH"] = (
        str(Path(sys.executable).parent) + os.pathsep + environment.get("PATH", "")
    )
    with log.open("a") as stream:
        subprocess.run(
            argv,
            cwd=cwd,
            env=environment,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )


def build(manifest, sources, output, repositories):
    if not set(repositories) <= candidate_repositories(manifest):
        raise ValueError(
            "Private repositories cannot enter public candidate preparation"
        )
    output.mkdir(parents=True, exist_ok=False)
    selected = [p for p in manifest["packages"] if p["repository"] in repositories]
    record = {
        "schema_version": 1,
        "manifest_sha256": identity(manifest),
        "packages": {},
    }
    results = []
    prepared = {}
    for package in selected:
        name = package["name"]
        repository = package["repository"]
        root = sources / repository
        project = root / package["project"]
        result = {"name": name, "status": "failed"}
        log = output / f"{name}-build.log"
        try:
            if repository not in prepared:
                dirty = subprocess.check_output(
                    ["git", "status", "--porcelain"],
                    cwd=root,
                    text=True,
                )
                if dirty:
                    raise ValueError(
                        f"Commit source changes before building {repository}"
                    )
                commit = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=root, text=True
                ).strip()
                prepare = root / "scripts/prepare_release_source.py"
                if prepare.is_file():
                    run([sys.executable, str(prepare)], root, log)
                prepared[repository] = commit
            configuration = tomllib.loads((project / "pyproject.toml").read_text())
            metadata = configuration["project"]
            wheel_options = (
                ["--config-setting=maturin.build-args=--locked"]
                if configuration.get("build-system", {}).get("build-backend")
                == "maturin"
                else []
            )
            if any(package.get(k) != v for k, v in project_facts(metadata).items()):
                raise ValueError("Project declarations differ from reviewed manifest")
            artifacts = output / "artifacts" / name
            artifacts.mkdir(parents=True)
            run(
                [
                    sys.executable,
                    "-m",
                    "build",
                    "--sdist",
                    "--no-isolation",
                    "--outdir",
                    str(artifacts),
                    str(project),
                ],
                root,
                log,
            )
            sdists = list(artifacts.glob("*.tar.gz"))
            if len(sdists) != 1:
                raise ValueError("Expected one candidate sdist")
            with tempfile.TemporaryDirectory(prefix="liuxin-candidate-build-") as temp:
                extracted = unpack(sdists[0], Path(temp) / "source")
                # Build from exactly the retained sdist, never a second checkout.
                run(
                    [
                        sys.executable,
                        "-m",
                        "build",
                        "--wheel",
                        "--no-isolation",
                        *wheel_options,
                        "--outdir",
                        str(artifacts),
                        str(extracted),
                    ],
                    extracted,
                    log,
                )
            wheels = list(artifacts.glob("*.whl"))
            if len(wheels) != 1:
                raise ValueError("Expected one candidate wheel")
            if subprocess.check_output(
                ["git", "status", "--porcelain", "--untracked-files=no"],
                cwd=root,
                text=True,
            ):
                raise ValueError(
                    "Build changed tracked source after the candidate freeze"
                )
            record["packages"][name] = {
                "repository": repository,
                "project": package["project"],
                "source_commit": prepared[repository],
                "version": metadata["version"],
                "artifacts": [
                    {"filename": p.name, "sha256": digest(p)}
                    for p in [wheels[0], sdists[0]]
                ],
            }
            provenance = project / "source-provenance.json"
            if provenance.is_file():
                record["packages"][name]["fixture_revisions"] = json.loads(
                    provenance.read_text()
                ).get("fixture_revisions", {})
            result["status"] = "built"
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            result["error"] = str(exc)
        results.append(result)
        write_json(output / "candidate.json", record)
        write_json(output / "build-report.json", {"packages": results})
        print(f"{name}: {result['status']}", flush=True)
    return int(any(r["status"] != "built" for r in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "ecosystem/manifest.json",
    )
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--repository",
        action="append",
        help="Build only this owning repository; repeatable",
    )
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    validate(manifest)
    repositories = set(args.repository or candidate_repositories(manifest))
    if not repositories <= manifest["repositories"].keys():
        parser.error("Unknown repository")
    # Native extensions must bind to the controller's Python ABI.
    os.environ["PYO3_PYTHON"] = sys.executable
    return build(manifest, args.sources.resolve(), args.output.resolve(), repositories)


if __name__ == "__main__":
    raise SystemExit(main())
