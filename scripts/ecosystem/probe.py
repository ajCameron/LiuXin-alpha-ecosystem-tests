"""Exercise published packages through their installed host interfaces."""

from __future__ import annotations

import importlib
import importlib.metadata as metadata
import importlib.resources as resources
import json
import os
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path


def distribution_probe(config):
    site = Path(sysconfig.get_path("purelib")).resolve()
    inventory = []
    for package in config["manifest"]["packages"]:
        if package["environment"] != "host":
            continue
        name = package["name"]
        distribution = metadata.distribution(name)
        assert distribution.version == config["lock"]["packages"][name]["version"], name
        assert Path(distribution.locate_file("")).resolve().is_relative_to(site), name
        entrypoints = {(ep.group, ep.name): ep for ep in distribution.entry_points}
        expected = {
            (group, key): value
            for group, entries in package["entry_points"].items()
            for key, value in entries.items()
        }
        actual = {
            key: ep.value
            for key, ep in entrypoints.items()
            if key[0].startswith(("liuxin.", "liuxin_alpha."))
        }
        assert expected == actual, (name, expected, actual)
        for (group, key), value in expected.items():
            if value.endswith(".json"):
                module, resource = value.split(":", 1)
                json.loads(resources.files(module).joinpath(resource).read_text())
            else:
                assert entrypoints[group, key].load() is not None
        for prefix in package["imports"]:
            module = importlib.import_module(prefix)
            origins = list(getattr(module, "__path__", ()))
            if getattr(module, "__file__", None):
                origins.append(module.__file__)
            assert origins and all(
                Path(path).resolve().is_relative_to(site) for path in origins
            ), prefix
        inventory.append(
            {"name": name, "version": distribution.version, "entry_points": len(actual)}
        )
    return inventory


def providers_probe():
    from LiuXin_alpha.plugins.provider_host import installed_provider_plugins

    discovered = installed_provider_plugins()
    expected = {ep.name for ep in metadata.entry_points(group="liuxin.providers")}
    assert {row.name for row in discovered} == expected
    exercised = []
    for ep in metadata.entry_points(group="liuxin.providers"):
        # Remote providers are constructed without querying their real services.
        if ep.name not in {
            "openlibrary",
            "google-books",
            "internet-archive",
            "wikidata",
            "api_example",
        }:
            continue
        plugin = ep.load()
        options = {"api_key": "ecosystem-fixture"} if ep.name == "google-books" else {}
        with plugin.factory("ecosystem-" + ep.name, options) as provider:
            assert provider.description.provider_id == "ecosystem-" + ep.name
        exercised.append(ep.name)
    return exercised


def database_probe():
    from LiuXin_alpha.databases.providers import open_database

    results = []
    for provider in ("python", "rust"):
        path = Path.cwd() / (provider + ".sqlite")
        database = open_database(
            database_provider=provider,
            metadata={"database_path": str(path)},
            db_type="SQLite",
            create=True,
            enable_maintenance=False,
        )
        try:
            assert path.is_file()
        finally:
            database.close()
        reopened = open_database(
            database_provider=provider,
            metadata={"database_path": str(path)},
            db_type="SQLite",
            create=False,
            enable_maintenance=False,
        )
        reopened.close()
        results.append(provider)
    url = os.environ.get("LIUXIN_TEST_POSTGRES_URL")
    if not url:
        raise RuntimeError("Controlled PostgreSQL service is required")
    import psycopg2

    with psycopg2.connect(url) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            assert cursor.fetchone() == (1,)
    return results


def compression_probe():
    from liuxin_alpha_plugins_compression import open_archive

    path = Path.cwd() / "roundtrip.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("example.txt", b"ecosystem fixture")
    with open_archive(path) as archive:
        assert archive.read("example.txt") == b"ecosystem fixture"
    return "zip payload read through installed compression plugin"


def main():
    config = json.loads(Path(sys.argv[1]).read_text())
    evidence = {}
    try:
        for name, probe in (
            ("distributions", lambda: distribution_probe(config)),
            ("providers", providers_probe),
            ("databases", database_probe),
            ("compression", compression_probe),
        ):
            try:
                evidence[name] = {"status": "passed", "result": probe()}
            except Exception as exc:
                evidence[name] = {"status": "failed", "error": repr(exc)}
        # Native worker wheels are exercised in their own interpreter. The torrent
        # suite additionally tests actual host/worker requests and local swarms.
        worker = config["environments"]["worker"]["executable"]
        result = subprocess.run(
            [
                worker,
                "-I",
                "-c",
                "import libtorrent, liuxin_torrent_worker; print(libtorrent.__version__)",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        evidence["torrent-worker"] = {
            "status": "passed" if result.returncode == 0 else "failed",
            "result": result.stdout,
            "error": result.stderr,
        }
    finally:
        Path(config["output"]).write_text(json.dumps(evidence, indent=2) + "\n")
    raise SystemExit(int(any(row["status"] != "passed" for row in evidence.values())))


if __name__ == "__main__":
    main()
