# Candidate admission recovery — 2026-12-20

Current checkpoint for the resumed work. The 2026-12-18 note is historical.
Implementation and validation are saved locally. All test jobs have finished and
the temporary PostgreSQL fixture is stopped. No full host or public ecosystem pass
is claimed.

## Decisions that remain in force

- Torrent remains private. Its two distributions stay in the 124-item inventory,
  but are rejected by candidate preparation. None of its source or artifacts was
  copied, changed or published. The public runner also blocks a complete baseline.
- Stop before a complete public baseline. All artifact/dependency/build locks are
  empty. Nothing was pushed, merged, published or registered with TestPyPI.
- TestPyPI trusted publishers still need registering. The exact projects and
  workflow/environment identities remain in the durable `testpypi-publishers.json`.
- Restore legacy Calibre-cache support and retain its full coverage. The six
  historical suites run by default. No legacy exclusion was added.

## Saved implementation and source

The original six source repositories use local branch
`testpypi-candidate-admission-20261218`. Their exact commits are recorded in
`ecosystem-results/admission-20261218/final-source-commits.json`.
The latest host commit is `319d6dcb586c20dd7693cd0947162759e0bb8f38`.
The SDK, 109 ports, providers, compression and Rust freezes are unchanged from the
previous checkpoint.

The resumed host fixes make archive subprocesses import installed code, retain
RAR and embedded polish fixtures, keep spawned test helpers importable, protect
source archives from conversion output, and isolate fixtures from real installed
providers/extensions. OPF subject assertions now cover the five subjects actually
present in the verified TXTz fixture. HTML detection uses the declared chardet
API consistently instead of changing when an optional detector is installed.

Harness isolation sets the reproducible timestamp only for dependency builds;
runtime SquashFS tests use their own explicit timestamps. Hypothesis storage is
isolated. Installed plugin probes and UnRAR PATH are configured. CI includes
Poppler, PostgreSQL and Xvfb. Release requirements trigger the upgrade scope check.

New user edits in the original host README, docs/README.md, docs/local-ingest.md
and docs/starter-library.md were left uncommitted and untouched. Pre-existing
submodule bytecode was preserved. Builds use clean local source clones. The host
fixture commit `352e6138b5abb9c72207bf59b60ccf6f4af6fd37` is still local-only;
hosted recursive checkout needs that fixture revision made available separately.

## Evidence

Durable evidence lives under `ecosystem-results/admission-20261218/` (Git-ignored).
Temporary task directory is `/tmp/liuxin-ecosystem-admission-20261218`.
The actual candidate bytes are durable, not just their logs.

- `build-resumed-final-v3/`: 122 retained wheel/sdist pairs, with component build
  records and exact source/fixture identities. Host input is `build-host-frozen-v7`.
- `admission-resumed-final-v3/report.json`: **122 admitted**,
  `complete_inventory: false`. All 244 durable files were checked against their
  recorded hashes. `upload-resumed-final-v3/` is only a local preparation directory.
- `preflight-resumed-final/report.json`: **incomplete**, 131 readiness blockers,
  including the private-repository boundary and intentionally empty locks.
- `root-tests-resumed-final.log`: **69 passed**. Ruff check and format passed;
  seven workflow YAML files and 63 shell blocks parsed.
- `archive-rust-frozen/`: **420 passed**, zero guard violations. The previous
  Cargo workspace check had 12 passing tests.
- Earlier archive validations remain retained: SDK 607 passed; all 109 port
  suites 5,509 passed; shared providers 14 passed; Gutenberg 72 passed;
  Linux compression 488 passed. The 119 non-host pure wheels were verified
  byte-equivalent to their tested payloads. Native Windows coverage remains in
  its owning CI lane.
- `archive-host-shards/`: the original complete runtime inventory covered
  **15,519** node IDs, with zero missing/unexpected IDs. It recorded 15,145 passed,
  176 call failures, four setup/teardown errors, and 187 unexpected skip violations.
  Error counts can overlap failed calls. Eleven additional skips were expected
  failures. Existing live-service exclusions remain explicit. This report is failed.
- `host-development-retry/`: 203/209 passed, six failures, zero guard violations.
  Four failures then passed `host-development-focus`; the encoding suites passed
  61 checks in `host-encoding-source-retry.log`. These are development evidence,
  not substitutes for the final frozen verification.
- `archive-host-resumed-frozen-v2/regressions`: **208 passed**, zero skips or
  guard violations. Its source-check run found a production test-package leak;
  that failure is preserved in the original report.
- The corrected wheel passed `host-wheel-content-inspection.json`. It removes
  seven test-only files and preserves every common production member byte:
  `host-v5-v6-equivalence.json`. The polishing helpers load only from the sdist,
  and their five installed-archive smoke cases pass without inner unittest skips.
- `archive-host-resumed-frozen-v3/` rechecks the corrected final archive: legacy
  **45 passed**, encoding **61 passed**, polishing **5 passed**, zero guard
  violations. Its source check found one dynamic-fixture-import violation; the
  final correction uses static imports and leaves the reviewed layer baseline
  unchanged.
- `archive-host-resumed-final-correction/`: **208 layer cases + 5 polishing cases
  passed** on the final archive, zero guard violations. Every final host-wheel member
  is identical to the prior corrected wheel (`host-v6-v7-equivalence.json`).
- `source-validation-summary-resumed.json`: all **638 original source node IDs**
  have passing cumulative evidence: 637 from the complete run, with the corrected
  frozen layer module replacing the single failure. This is explicitly cumulative,
  not a claim that one complete source invocation passed.
- `resumed-validation-summary.json` and `latest.json` identify the current artifacts,
  checks and remaining blockers. Production wheel inspection also passed.
- `recovered-coverage.json` records historical recovery accounting: the scoped
  frozen run passes 175 formerly failing cases and 33 formerly skipped cases.
  One original failed case and 165 skips remain (154 unexpected, 11 expected
  failures). This accounting is not a fresh complete-host run.

## Outstanding boundaries

The reader-language comparison remains unresolved. With PDF tooling present it
reaches unsupported ZIP fixtures; investigating beyond them reaches DRM-handling
code. Work on that path was stopped. No bypass was implemented, no test exclusion
was added to the manifest, and the existing test is unchanged in the final source.

The scoped final verification retains the 208 recovered regression cases through
the production-payload equivalence check and separately checks all legacy/cache,
encoding, polishing and host source cases on the corrected archive. Its scope
record explicitly retains the unresolved reader test and says
`full_host_pass: false`. Do not turn cumulative/scoped results into a complete host
or published ecosystem pass.

The isolated PostgreSQL 16 fixture at localhost port 55438 is stopped. Its retained
state is in the task's `postgres-data/` directory. No validation job remains active.
Test tools/checksums are in `runtime-tools/provenance.json` and
`poppler-tools/provenance.json`; the final host/CLI wheels remain installed in
`integration-venv`.

The ecosystem implementation is committed locally on
`testpypi-candidate-admission-20261218` (implementation commit `44d5c06`, followed by
this finalized recovery note). Preserve the outstanding coverage and publication
boundaries above. Do not trigger a public complete-baseline run under the current
privacy decision.
