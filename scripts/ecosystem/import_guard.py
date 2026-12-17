"""Stdlib-only import guard, installed in test venvs and inherited by workers."""

import importlib.abc
import importlib.machinery
import json
import os
import sys
from pathlib import Path


class InstalledOnly(importlib.abc.MetaPathFinder):
    """Reject source modules before executing their bodies."""

    def __init__(self, prefixes, site):
        self.prefixes = prefixes
        self.site = Path(site).resolve()

    def find_spec(self, fullname, path=None, target=None):
        if not any(
            fullname == p or fullname.startswith(p + ".") for p in self.prefixes
        ):
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is None:
            return None
        origins = list(spec.submodule_search_locations or ())
        if spec.origin and spec.origin not in {"built-in", "frozen"}:
            origins.append(spec.origin)
        if any(not Path(p).resolve().is_relative_to(self.site) for p in origins):
            raise ImportError(
                f"Ecosystem source shadowing rejected: {fullname}: {origins}"
            )
        return spec


def activate():
    if os.environ.get("LIUXIN_INSTALLED_ECOSYSTEM") != "1":
        return
    configuration = Path(__file__).with_suffix(".json")
    settings = json.loads(configuration.read_text())
    sys.meta_path.insert(0, InstalledOnly(settings["prefixes"], configuration.parent))
