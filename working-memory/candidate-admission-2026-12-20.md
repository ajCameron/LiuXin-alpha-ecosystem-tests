# Candidate admission recovery — 2026-12-20

Current checkpoint for the resumed work. The 2026-12-18 note is historical.
Final frozen regression/source verification is running; update the results below
before closing this checkpoint. No full host or public ecosystem pass is claimed.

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
The latest host commit is `b643e7c2ba27b2eb614657d5faef6493d6929090`.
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

- `build-resumed-final/`: 122 retained wheel/sdist pairs, with component build
  records and exact source/fixture identities. Host input is `build-host-frozen-v5`.
- `admission-resumed-final/report.json`: **122 admitted**,
  `complete_inventory: false`. All 244 durable files were checked against their
  recorded hashes. `upload-resumed-final/` is only a local preparation directory.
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
- Final verification is `archive-host-resumed-frozen-v2/` and its sibling log in
  the task directory. The first directory without `-v2` was intentionally stopped
  after an installation command used the wrong example version; it is not evidence
  for the frozen wheel. The corrected install uses CLI example version 1.0.0.

## Outstanding boundaries

The reader-language comparison remains unresolved. With PDF tooling present it
reaches unsupported ZIP fixtures; investigating beyond them reaches DRM-handling
code. Work on that path was stopped. No bypass was implemented, no test exclusion
was added to the manifest, and the existing test is unchanged in the final source.

The scoped final verification covers 208 other recovered regression cases, all
45 legacy/cache cases, the encoding modules, and the complete host source checks.
Its scope record explicitly retains the unresolved reader test and says
`full_host_pass: false`. The original full-run skips also remain visible. Do not
turn cumulative/scoped results into a complete host or published ecosystem pass.

The isolated PostgreSQL 16 fixture uses localhost port 55438 and the task's
`postgres-data/` directory. Stop it after the final verification. Test tools and
checksums are in `runtime-tools/provenance.json` and `poppler-tools/provenance.json`.
Do not reinstall wheels while verification is running.

Finish collecting the active frozen results, retain their logs/JSON/JUnit,
update this checkpoint, stop the local fixture server, and save the ecosystem
repository changes on a local candidate branch. Publication remains deferred.
