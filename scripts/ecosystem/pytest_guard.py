"""Pytest policy loaded explicitly by the installed-ecosystem subprocess."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest


class Guard:
    """Reject source imports and unexplained missing coverage; preserve evidence."""

    def __init__(self, settings: dict, destination: Path):
        self.settings = settings
        self.destination = destination
        self.results = []
        self.origins = {}
        self.violations = []
        self.excluded = []
        self.collected = []

    def check_origins(self):
        prefixes = tuple(self.settings["prefixes"])
        site = Path(self.settings["site"]).resolve()
        for name, module in list(sys.modules.items()):
            if not any(name == p or name.startswith(p + ".") for p in prefixes):
                continue
            paths = list(getattr(module, "__path__", ()))
            filename = getattr(module, "__file__", None)
            if filename:
                paths.append(filename)
            for value in paths:
                path = Path(value).resolve()
                self.origins[name] = str(path)
                if not path.is_relative_to(site):
                    violation = f"Source import: {name} from {path}"
                    if violation not in self.violations:
                        self.violations.append(violation)

    def pytest_collection_modifyitems(self, config, items):
        remaining = []
        rules = self.settings.get("excluded_tests", {})
        for item in items:
            reason = rules.get(item.nodeid)
            if reason:
                self.excluded.append({"nodeid": item.nodeid, "reason": reason})
                config.hook.pytest_deselected(items=[item])
            else:
                remaining.append(item)
        items[:] = remaining
        self.collected = [item.nodeid for item in remaining]
        stale = set(rules) - {row["nodeid"] for row in self.excluded}
        self.violations.extend(f"Stale exclusion: {nodeid}" for nodeid in sorted(stale))
        self.check_origins()

    def pytest_runtest_logreport(self, report):
        self.results.append(
            {
                "nodeid": report.nodeid,
                "when": report.when,
                "outcome": report.outcome,
                "reason": str(report.longrepr)
                if report.skipped or report.failed
                else "",
            }
        )
        if report.skipped and not hasattr(report, "wasxfail"):
            self.violations.append(
                f"Unexpected skip: {report.nodeid}: {report.longrepr}"
            )
        if hasattr(report, "wasxfail"):
            if report.outcome == "passed":
                self.violations.append(f"Unexpected pass: {report.nodeid}")
            else:
                self.excluded.append(
                    {
                        "nodeid": report.nodeid,
                        "reason": "Expected failure: " + str(report.wasxfail),
                    }
                )
        self.check_origins()

    def pytest_collectreport(self, report):
        if report.skipped or report.failed:
            self.violations.append(
                f"Collection {report.outcome}: {report.nodeid}: {report.longrepr}"
            )

    def pytest_sessionfinish(self, session, exitstatus):
        self.check_origins()
        if self.violations:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
        self.destination.write_text(
            json.dumps(
                {
                    "exit_code": int(session.exitstatus),
                    "tests": self.results,
                    "collected": self.collected,
                    "origins": self.origins,
                    "violations": self.violations,
                    "coverage_gaps": self.excluded,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


def main():
    settings = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    # Only suite support modules are admitted. Application source is deliberately
    # absent from sys.path; the guard also catches conftests that inject it later.
    sys.path.insert(0, settings["suite_root"])
    os.chdir(settings["suite_root"])
    guard = Guard(settings, Path(settings["evidence"]))
    raise SystemExit(
        pytest.main(
            [
                "-q",
                "-p",
                "liuxin_testing.pytest_plugin",
                "--import-mode=importlib",
                "-o",
                "pythonpath=",
                "-o",
                "addopts=",
                "-o",
                "xfail_strict=true",
                "--junitxml=" + settings["junit"],
                *settings["paths"],
                *settings.get("args", []),
            ],
            plugins=[guard],
        )
    )


if __name__ == "__main__":
    main()
