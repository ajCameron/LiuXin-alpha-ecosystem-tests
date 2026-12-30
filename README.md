# LiuXin-alpha ecosystem tests

Test published LiuXin packages together in fresh virtual environments. This
repository owns the ecosystem runner, reviewed package inventory and release
locks, integration probes, evidence verifier, and compatibility CI.

Implementation-specific tests stay with the host, SDK, and plugin repositories.
The runner obtains their matching suites from release sdists or immutable test
bundles; it never installs application code from a working checkout. Shared
public-contract scenarios belong here when they can exercise installed packages
without relying on implementation internals.

## Quick start

Use Python 3.14 for the controller. Complete runs also need Python 3.13 for the
torrent worker and the local service tools described in the guide.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/python scripts/run_ecosystem_tests.py --preflight --output ecosystem-results/readiness
```

**The initial baseline is incomplete.** Preflight currently reports 130 missing
artifact/dependency/build-lock entries. Passing harness tests do not establish
that the published ecosystem passes. Fixture admission work also remains in
the package repositories.

Read the [running and release-gate guide](docs/ecosystem-testing.md) for pinned
and latest lanes, TestPyPI/PyPI selection, fixture admission, and reusable CI.

To prepare the initial release set, follow the
[candidate archive workflow](docs/candidate-admission.md). It builds wheels from
retained sdists, checks packaged suite inputs, and prepares the exact admitted
bytes for TestPyPI. Local admission is distinct from the published ecosystem gate.

## Repository layout

- `scripts/ecosystem/`: isolation, artifact resolution, suite execution, installed
  package probes, and the runner's own tests.
- `scripts/run_ecosystem_tests.py`: command-line entry point.
- `scripts/verify_ecosystem_gate.py`: verify evidence against a candidate release.
- `ecosystem/`: reviewed distribution/suite inventory and candidate baseline.
- `.github/workflows/ecosystem.yml`: harness checks, installed ecosystem runs,
  and the reusable workflow consumed by module repositories.

The initial implementation was extracted from `ajCameron/LiuXin-alpha`, based on
host commit `38fa44df991ea2b9bb9cf4d014d481697ad8ddec` and its subsequent ecosystem
runner work. The inherited license is GPL-3.0-only; see [LICENSE](LICENSE).
