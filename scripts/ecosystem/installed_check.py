"""Verify requested extras, exact versions and wheel origins in a fresh venv."""

import importlib.metadata as metadata
import json
import sys
import sysconfig
from pathlib import Path

from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.utils import canonicalize_name


def main():
    config = json.loads(Path(sys.argv[1]).read_text())
    site = Path(sysconfig.get_path("purelib")).resolve()
    actual = {
        canonicalize_name(d.metadata["Name"]): d for d in metadata.distributions()
    }
    expected = config["versions"]
    if set(actual) != set(expected):
        raise RuntimeError(
            f"Unexpected installation inventory: missing={set(expected) - set(actual)}, extra={set(actual) - set(expected)}"
        )
    for name, version in expected.items():
        dist = actual[name]
        assert dist.version == version, (name, version, dist.version)
        assert Path(dist.locate_file("")).resolve().is_relative_to(site), name
    for package in config["packages"]:
        for raw in actual[package["name"]].requires or []:
            requirement = Requirement(raw)
            if requirement.marker and not any(
                requirement.marker.evaluate({"extra": extra})
                for extra in ["", *package["extras"]]
            ):
                continue
            name = canonicalize_name(requirement.name)
            if name not in actual or not requirement.specifier.contains(
                actual[name].version, prereleases=True
            ):
                raise RuntimeError(
                    f"Unsatisfied optional/runtime requirement: {package['name']} -> {raw}"
                )
    print(
        json.dumps(
            {
                "distributions": {name: dist.version for name, dist in actual.items()},
                "extras": {p["name"]: p["extras"] for p in config["packages"]},
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
