#!/usr/bin/env python3
"""Prepare admitted bytes for TestPyPI, or verify their published counterparts."""

import argparse
import hashlib
import json
import shutil
import urllib.error
from pathlib import Path

from ecosystem.admission import admit
from ecosystem.runner import check_artifact, digest, fetch, identity


def check_index(candidate, *, allow_missing):
    """Refuse conflicts before upload and require every retained hash afterward."""
    for name, package in candidate["packages"].items():
        url = f"https://test.pypi.org/pypi/{name}/{package['version']}/json"
        try:
            published = json.loads(fetch(url))["urls"]
        except urllib.error.HTTPError as exc:
            if allow_missing and exc.code == 404:
                continue
            raise
        by_name = {row["filename"]: row for row in published}
        expected = {row["filename"] for row in package["artifacts"]}
        if set(by_name) - expected:
            raise ValueError(f"TestPyPI version contains unexpected files: {name}")
        for artifact in package["artifacts"]:
            row = by_name.get(artifact["filename"])
            if row is None and allow_missing:
                continue
            if (
                row is None
                or row.get("yanked")
                or row["digests"]["sha256"] != artifact["sha256"]
            ):
                raise ValueError(
                    f"TestPyPI artifact is missing, yanked or conflicting: {artifact['filename']}"
                )
            if not allow_missing:
                downloaded = {
                    "filename": row["filename"],
                    "url": row["url"],
                    "sha256": row["digests"]["sha256"],
                }
                check_artifact(downloaded, "testpypi")
                if hashlib.sha256(fetch(row["url"])).hexdigest() != artifact["sha256"]:
                    raise ValueError(f"Published bytes differ: {artifact['filename']}")


def prepare(manifest, candidate, admission, artifacts, output):
    if (
        admission.get("kind") != "local-artifact-admission"
        or admission.get("status") != "admitted"
    ):
        raise ValueError("Candidate artifacts have not passed admission")
    if admission.get("candidate_sha256") != identity(candidate):
        raise ValueError("Admission describes different candidate bytes")
    fresh = admit(manifest, candidate, artifacts, admission["repositories"])
    if fresh != admission:
        raise ValueError(
            "Retained artifacts or inventory differ from admission evidence"
        )
    output.mkdir(parents=True, exist_ok=False)
    for name, package in candidate["packages"].items():
        for row in package["artifacts"]:
            destination = output / row["filename"]
            if destination.exists():
                raise ValueError("Duplicate publication filename")
            source = artifacts / name / row["filename"]
            if digest(source) != row["sha256"]:
                raise ValueError(f"Artifact changed before upload: {source.name}")
            shutil.copyfile(source, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--admission", type=Path)
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check-index", action="store_true")
    parser.add_argument("--allow-missing", action="store_true")
    args = parser.parse_args()
    candidate = json.loads(args.candidate.read_text())
    if args.check_index:
        check_index(candidate, allow_missing=args.allow_missing)
    else:
        if not all((args.manifest, args.admission, args.artifacts, args.output)):
            parser.error(
                "Preparing an upload requires manifest, admission, artifacts and output"
            )
        prepare(
            json.loads(args.manifest.read_text()),
            candidate,
            json.loads(args.admission.read_text()),
            args.artifacts,
            args.output,
        )


if __name__ == "__main__":
    main()
