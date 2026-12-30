#!/usr/bin/env python3
"""Install checksum-pinned Linux tools required by the installed archive suites."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path
from zipfile import ZipFile

from ecosystem.admission import safe_path

# Matches the owning compression repository's reviewed .ci/install_decoders.py.
URL = "https://www.rarlab.com/rar/unrarsrc-7.3.3.tar.gz"
SHA256 = "d4221a218c58be33154e0aba4249b6f5eb022e9f72fa7ba3d61906f63be8c970"
USER_AGENT = "LiuXin-ecosystem-tests/0.1"


def open_download(url, *, timeout):
    """Identify the installer; upstream rejects urllib's generic user agent."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install_engine(spec, output, cache):
    archive = output / spec["url"].rsplit("/", 1)[1]
    cached = cache / archive.name if cache else None
    if cached is not None and cached.is_file():
        shutil.copyfile(cached, archive)
    else:
        with open_download(spec["url"], timeout=120) as response:
            with archive.open("wb") as stream:
                shutil.copyfileobj(response, stream)
    if file_hash(archive) != spec["archive_sha256"]:
        raise ValueError(f"Tool archive checksum mismatch: {spec['name']}")
    target = output / safe_path(spec["name"])
    target.mkdir()
    if archive.name.endswith(".zip"):
        with ZipFile(archive) as source:
            for name in source.namelist():
                safe_path(name)
            source.extractall(target)
    else:
        with tarfile.open(archive) as source:
            source.extractall(target, filter="data")
    executable = target / safe_path(spec["path"])
    if file_hash(executable) != spec["sha256"]:
        raise ValueError(f"Tool executable checksum mismatch: {spec['name']}")
    if not executable.name.endswith(".jar"):
        executable.chmod(executable.stat().st_mode | 0o100)
    return spec | {"executable_or_jar": str(executable)}


def install(output, *, cache=None, decoder_only=False):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    with open_download(URL, timeout=60) as response:
        data = response.read(4 * 1024**2 + 1)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("UnRAR checksum mismatch; review the upstream change")
    archive = output / "unrar-source.tar.gz"
    archive.write_bytes(data)
    with tarfile.open(archive) as source:
        source.extractall(output, filter="data")
    with (output / "build.log").open("w") as log:
        subprocess.run(
            ["make", "-j2"],
            cwd=output / "unrar",
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    executable = output / "unrar/unrar"
    record = {
        "url": URL,
        "download_sha256": SHA256,
        "executable": str(executable),
        "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
    }
    variables = {"LIUXIN_UNRAR": str(executable)}
    records = {"unrar": record, "engines": []}
    if not decoder_only:
        inventory = json.loads(
            (Path(__file__).resolve().parents[1] / "ecosystem/tools.json").read_text()
        )
        for spec in inventory["tools"]:
            tool = install_engine(spec, output, cache)
            records["engines"].append(tool)
            variables[spec["environment_variable"]] = tool["executable_or_jar"]
            print(f"Verified {spec['name']}", flush=True)
    (output / "provenance.json").write_text(json.dumps(records, indent=2) + "\n")
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as stream:
            for name, value in variables.items():
                stream.write(f"{name}={value}\n")
    for name, value in variables.items():
        print(f"{name}={value}")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, help="Reuse verified downloaded archives")
    parser.add_argument("--decoder-only", action="store_true")
    args = parser.parse_args()
    install(args.output, cache=args.cache, decoder_only=args.decoder_only)
