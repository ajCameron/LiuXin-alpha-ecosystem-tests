# Published ecosystem testing

Run these commands from a checkout of
[`LiuXin-alpha-ecosystem-tests`](https://github.com/ajCameron/LiuXin-alpha-ecosystem-tests).
The host, SDK and plugin repositories retain their implementation-specific suites.

The ecosystem runner tests installed releases together on Linux. It never builds
or installs application packages from the working checkout. The reviewed
inventory currently contains 124 distributions, including all 109 Calibre ports,
the host, SDK, providers, compression, Rust, torrent and contract examples.

**The initial baseline is a candidate inventory, not a successful release.** Its
artifact hashes and dependency locks are deliberately empty. A normal pinned run
reports 130 readiness blockers until published candidates establish those locks.
This is not evidence that all those candidates are currently published or usable.

## Running

Use Python 3.14 for the controller and host, with Python 3.13 available for the
torrent worker. The controller needs `packaging>=24,<27`; each run creates its own
venvs without system site packages. There is also a standalone SDK environment.
The output directory must not already exist; previous evidence is never replaced.

```sh
python3.14 -m pip install -r requirements.txt

# Offline inventory/readiness checks; missing hashes produce a nonzero exit.
python3.14 scripts/run_ecosystem_tests.py --check-inventory /path/to/dev
python3.14 scripts/run_ecosystem_tests.py --preflight --output /tmp/ecosystem-readiness

# Test the recorded baseline exactly.
python3.14 scripts/run_ecosystem_tests.py --lane pinned --index testpypi \
  --output /tmp/ecosystem-pinned

# Resolve the newest eligible versions independently, then test them together.
python3.14 scripts/run_ecosystem_tests.py --lane latest --index testpypi \
  --output /tmp/ecosystem-latest

# First baseline or deliberately revised candidate versions: resolve their
# artifacts/dependencies, test, and emit a proposed lock without changing pins.
python3.14 scripts/run_ecosystem_tests.py --lane pinned --resolve-lock \
  --lock ecosystem/baseline.json --output /tmp/ecosystem-candidate
```

Pass `--python` and `--worker-python` for explicit interpreter locations. Provision
a disposable PostgreSQL database with `LIUXIN_TEST_POSTGRES_URL`, and a local
qBittorrent executable with `LIUXIN_TEST_QBITTORRENT`. CI installs qBittorrent,
archive and filesystem-image tools. Tests requiring additional capabilities,
fixtures or services must pass their prerequisites; unexpected skips fail.
Torrent tests receive the fresh worker interpreter through
`LIUXIN_TEST_NATIVE_PYTHON` and use local synthetic swarms.

The pinned lane requires exact ecosystem wheel/sdist hashes and a complete
third-party dependency and build-tool lock for each environment. The latest lane admits prereleases
on TestPyPI and excludes them on PyPI. It chooses the newest release satisfying
the interpreter requirement before dependency resolution; a missing native wheel
or incompatible dependency is a failure, not a reason to silently choose an older
release. Explicitly pinned candidate versions use `--resolve-lock` only when
intentionally proposing a new dependency resolution.

Ecosystem wheels and sdists come exclusively from the selected index. Third-party
dependencies and test tools come from PyPI. No `--extra-index-url` is used. All
downloads are checked against SHA256 hashes, and installation uses the downloaded
wheels offline. Third-party source-only releases can be built with explicitly
locked build tools, disabled build isolation and no index access during the build;
their source and resulting wheel hashes are retained. Pinned replay rejects a
different build. Ecosystem packages always require published wheels.
Optional requirements, installed versions, entry points and
import locations are checked in addition to `pip check`.

## Suite and package admission

`ecosystem/manifest.json` records package locations, runtime/test extras,
deliberately excluded development extras, interpreter requirements, import roots,
entry points, and suite ownership. `--check-inventory` reconciles names, extras,
Python requirements and entry points against all seven checkouts. Run it whenever
adding a distribution or changing optional features; a newly discovered package
requires review rather than automatic exclusion. The duplicate compatibility
provider locations under the host are not separately published distributions.

Suites normally come from the exact sdist accompanying each installed wheel.
Publish tests, scripts and required fixtures in that sdist. For suites maintained
outside a distribution, `source` can identify a separate immutable `.tar.gz`
bundle using `filename`, HTTPS `url` and `sha256`; `subdirectory` selects its root.
The manifest fingerprint binds that bundle to the candidate. Pin any test-data
submodule content inside the bundle; the runner does not read a developer's
mutable checkout as a fixture fallback. `required_files` makes missing loader
ZIPs explicit, and `fixture_environment` maps suite environment names to relative
fixture paths. Archive links and escaping paths are rejected.

Known admission work remains in the packages: the shared provider suite must be
published with its fixtures; port test bundles need their loader ZIPs; host tests
need the matching data fixtures; Rust's optional host tests need installed-mode
support rather than a checkout-only `--host` fixture. These conditions are reported
as missing coverage or test failures until addressed. They do not produce green
results.

Each suite runs in a separate process. Host runtime tests and source/script tests
are separate reported suites, as are Rust's `cargo test --workspace --locked`
checks against its published sources (a Rust toolchain is required). SDK tests additionally run without the host
installed. The runner sets `LIUXIN_INSTALLED_ECOSYSTEM=1`; host conftest respects it
by avoiding source-path insertion and the Clint stand-in. An import guard in each
venv also protects child processes from loading ecosystem modules out of source
trees. Normal checkout testing retains its existing behavior.

Live website/credential tests have explicit node-ID exclusions with reasons.
They appear as coverage gaps. Stale exclusions, unexpected collection skips,
unexpected runtime skips and unexpected passes fail. Expected failures remain
visible as coverage gaps. Success means **controlled ecosystem passed**; it does
not assert that excluded public services were tested. Do not add exclusions just
to conceal unavailable optional modules or unpublished packages.

## CI and upgrade gates

The `Published Ecosystem` workflow supports manual dispatch and reusable workflow
calls, runs both lanes nightly, and tests candidate baseline/dependency changes
on PRs and pushes. Unrelated PRs get a skipped pinned job rather than a missing
required status. Latest failures remain visible and are not a prerequisite of
the pinned upgrade gate.

1. Publish the candidate artifacts to TestPyPI through their existing release
   workflows. This runner never publishes anything.
2. Resolve/test the intended candidate versions. Review the emitted
   `resolved-lock.json`, coverage and failures. Only a passed candidate is eligible
   to replace `ecosystem/baseline.json` in an upgrade PR.
3. Run the pinned lane again against the proposed complete lock. Require
   **Pinned ecosystem upgrade gate** in repository rules for upgrade merges.
4. Have each production publisher depend on this repository's reusable workflow
   at an immutable commit, passing `ecosystem_ref` for the reviewed candidate
   commit. Before upload, verify the actual retained distributions:

   ```sh
   python3.14 scripts/verify_ecosystem_gate.py \
     --report evidence/report.json --manifest ecosystem/manifest.json \
     --lock ecosystem/baseline.json \
     --distribution dist/package.whl --distribution dist/package.tar.gz
   ```

   Obtain evidence from the trusted successful CI job for that candidate, not an
   arbitrary uploaded report. The verifier checks complete stage coverage,
   manifest/lock fingerprints and distribution bytes. Publish those artifacts
   without rebuilding them. Repeat verification against PyPI after publication
   with `--lane pinned --index pypi --reindex --lock PATH_TO_TESTED_LOCK`.
   Reindexing accepts only matching versions, filenames and hashes; it does not
   resolve newer dependencies. Review its emitted production lock separately.

A module can call the workflow with its proposed metadata at an immutable commit:

```yaml
jobs:
  ecosystem:
    uses: ajCameron/LiuXin-alpha-ecosystem-tests/.github/workflows/ecosystem.yml@<FULL_ECOSYSTEM_COMMIT_SHA>
    with:
      ecosystem_ref: <FULL_ECOSYSTEM_COMMIT_SHA>
      candidate_repository: ${{ github.repository }}
      candidate_ref: ${{ github.sha }}
      candidate_project: pyproject.toml
      index: testpypi
```

Use the same reviewed commit for `uses` and `ecosystem_ref`. A caller's Git SHA
belongs to its module repository: never pass it as `ecosystem_ref`. The runner
always checks out this repository, while `candidate_repository`/`candidate_ref`
select a separate metadata-only checkout. No module checkout is installed. The
optional project check rejects versions, dependencies, extras, Python requirements
or entry points that differ from the reviewed release set. Reusable calls always
run the pinned gate regardless of the caller's PR diff. Calls without candidate
metadata still verify the complete ecosystem manifest and lock.

The host retains a small workflow caller pinned to an ecosystem commit. Update
both its `uses` pin and `ecosystem_ref` when adopting a revised baseline. Package
unit tests and SDK contract definitions continue to be maintained with their
owning implementation; shared installed-package scenarios can be added here.

The reusable workflow and verifier are supplied here. **Repository required-check
settings and adoption by publisher workflows are not configured by this
checkout change.** Until configured, the workflow can detect incompatibility but
cannot prevent another repository from publishing. A green latest run never
automatically advances the pinned baseline.

## Evidence and harness validation

Every run retains JSON status, a Markdown summary, resolved artifacts/dependencies,
interpreter facts, installation logs and suite logs. Executed pytest suites additionally
produce JUnit and JSON test/import evidence. Reports identify stages that could
not run after prerequisite failures. CI retains these artifacts for 90 days.
Fresh environments and owned runtime state are removed after the run; failed
commands keep their logs. A timeout terminates the owned process group.

```sh
python3.14 -m pip install -r requirements-dev.txt
python3.14 -m pytest -q
```

The harness tests use controlled artifact fixtures, including a real wheel
installed offline into a new venv. They validate the runner; they are not a
substitute for a successful published-ecosystem run.
