# Candidate admission and legacy restoration — 2026-12-18

Latest state: [2026-12-20 recovery checkpoint](candidate-admission-2026-12-20.md).

Status: resumed on 2026-12-20. The first complete host runtime run finished with
failures; archive portability fixes and focused reruns are in progress. The earlier
122 permitted candidates were admitted. No complete published baseline or gate pass.

## Explicit user decisions

- Keep torrent private; stop before a complete public baseline.
- TestPyPI trusted publishers still need registering.
- Restore the six legacy Calibre-cache suites and keep their full coverage.
- Include the existing sibling working changes in local source freezes.

Torrent source, tests and artifacts were not copied, edited or published. Its two
distributions remain in the 124-package inventory. Candidate build/admission/upload
preparation rejects private repositories before accessing their source/artifacts.
A 122-package admission explicitly has `complete_inventory: false`.
No push, merge, publication, account administration or trusted-publisher registration
has occurred. Baseline artifact/dependency/build locks remain empty deliberately.

## Saved implementation

- Builds require committed sources and build wheels from exact retained sdists.
- Admission checks package/metadata/entry-point parity, hashes, platform/ABI tags,
  fixture paths and source/fixture provenance; it cannot certify the published gate.
- TestPyPI-only upload preparation revalidates exact bytes and detects conflicting
  releases. Six manual owning-repository workflows retain evidence; publishing is off
  by default and SDK tag/main-ancestry checks remain intact.
- Source archives include host data/provenance/docs/source checks, port loader ZIPs,
  provider shared tests/Gutenberg ZIP builder, and the pinned Rust test helper.
- Tool provisioning verifies UnRAR and six external engine downloads by checksum.
  CI uses PostgreSQL and Xvfb; the local WSL display also passed the Tk smoke check.
- The six legacy cache modules run by default. Reads use Catalog's Expression
  projection; supported writes use canonical policy/native custom fields. A separate
  read-only backend opens real Calibre libraries without changing their bytes.
  Added regressions cover identity, metadata/custom values, writes and reloads.
- Hypothesis is declared in the host test extra; the property suite imports its
  moved helpers from their actual owner. Source-monitoring tests inspect live
  processes before termination, avoiding assertions about post-kill procfs races.
- Pytest evidence includes collected node IDs for complete-coverage accounting.

## Local source freezes

All six originals use branch `testpypi-candidate-admission-20261218`:

| Repository | Commit |
| --- | --- |
| LiuXin-alpha-plugins | `70fccddfb5a516c3339114e0acfe0908db28df0f` |
| LiuXin-alpha-calibre-plugin-ports | `453346d9516e55dc7b6455e664f457cb752a4974` |
| LiuXin-alpha-providers | `bf29bd1a18d586f8a5844b4d74b9201112bb8b66` |
| LiuXin-alpha-plugins-compression | `6b273f529fb61b2cb3a66c7dad2db32a4483c94a` |
| LiuXin-alpha-rust | `53543dcca10875e94e1e34b889abc29fbe77ac80` |
| LiuXin-alpha | `31bb874b6ca7efeacceee26547b13e1bd318c6a3` |

The host's pre-existing untracked submodule bytecode was preserved. Packaging uses
fresh clean clones with fixture commit `352e6138b5abb9c72207bf59b60ccf6f4af6fd37`.
That data commit is local and not yet available on GitHub; hosted recursive checkout
will require it to be made available. Never push the provisional temp snapshots:
they inherited incorrect Windows executable modes. Final commits are in originals.
Git identity was supplied per command as `Codex <noreply@openai.com>`.

## Evidence and recovery

Task directory: `/tmp/liuxin-ecosystem-admission-20261218`.
Durable, Git-ignored evidence: `ecosystem-results/admission-20261218/`.
Final source clones: task directory `final-sources/`.
Final candidates: `build-frozen-final/`; admission: `admission-frozen-final/`.
`final-source-commits.json` and `patches-final/` retain source history/deltas.
`testpypi-publishers.json` records the exact registration list; its status is
`registration-required-confirmed-by-user`.

Completed checks:

- 122 wheel/sdist pairs passed final admission; complete inventory is false.
- 119 non-host Python wheels have identical member bytes to tested wheels (excluding
  the generated RECORD): `frozen-wheel-equivalence.json`.
- SDK archive: 607 passed; all 109 port suites: 5,509 passed; shared providers: 14
  passed; corrected Gutenberg: 72 passed.
- Compression Linux archive: 488 passed, zero unexpected skips/guard violations.
  Five native Windows cases remain explicitly covered by the owning Windows CI lane.
- Legacy/cache installed archive: 45 passed, zero skips or guard violations
  (`archive-legacy-frozen`). The layer ratchet passed unchanged (2,230 modules).
- Broader development custom-column run: 450 passed, one now-fixed identifiers
  failure and 20 unconfigured PostgreSQL skips. This is not final gate evidence.
- Rust archive: 420 passed; Cargo workspace: 12 passed. The rebuilt frozen native
  wheel is being rechecked in `archive-rust-frozen`.
- Root harness: 65 passed; Ruff passed. Seven workflows/63 shell blocks parsed.
- Full host source checks: 637 passed; the last telemetry timing assertion was
  fixed and its full module plus documentation checks are rerunning in
  `archive-source-retry`.

## Work running / remaining

The final host inventory collected **15,519** runtime cases with no guard violations
and the existing 18 explicit live-service exclusions. The slow sequential run was
interrupted intentionally; its partial result is not a pass. `run_host_shards.py`
runs the entire collected file inventory in eight isolated partitions (four workers),
compares each partition's collected/executed IDs, and records any coverage gap.
Its output is `archive-host-shards/` and `archive-host-shards.log`. No legacy cases
are excluded. All 122 frozen wheels are installed in `integration-venv`.

An isolated PostgreSQL 16 fixture is running at localhost port 55438; database and
user are `liuxin_test`, with local test authentication only. Data directory is
`postgres-data/` under the task directory. Stop it after validation with its pg_ctl.
Runtime engines and their verified paths are in `runtime-tools/provenance.json`.

Finish the active host/Rust/source checks, address real failures without hiding
coverage, retain final reports, and save the ecosystem repository changes. Update
this note with actual outcomes. Do not publish or manufacture a complete baseline.
Registration, SDK release readiness and the unavailable fixture commit remain
external prerequisites for any later authorized publication work.

## Resume checkpoint — 2026-12-20

- Recovered all eight complete host partitions: 15,519 collected/executed node IDs,
  zero missing/unexpected IDs; 15,145 passed, 176 call failures, four setup/teardown
  errors, and 187 unexpected skip violations. JUnit also records 11 expected-failure
  skips. Counts overlap for failed calls with teardown errors. Evidence is now
  durable under `archive-host-shards/`; `host-validation-summary.json` is failed.
- Frozen Rust recheck completed: 420 passed, zero guard violations. Host source
  retry completed: 31 passed; cumulative source evidence covers all 638 cases.
- Harness recheck after resumed changes: 68 passed (`root-tests-resumed-v2.log`);
  Ruff passed; seven YAML workflows / 63 shell blocks parsed.
- Host archive portability commit is now
  `ceee56137691aef0b8e6e2c2ec0c0e074b6774b2`. It selects installed imports for
  archive subprocesses, retains RAR/upstream polish fixtures, keeps spawned test
  helpers importable, protects archive roots from conversion output, and isolates
  lifecycle fixtures from the fully installed ecosystem. No tests were removed.
- New user changes in the original host README, docs/README.md, docs/local-ingest.md
  and docs/starter-library.md were preserved outside this commit. Submodule bytecode
  was also preserved. The final source clone contains committed work only.
- Harness runtime isolation no longer forces SOURCE_DATE_EPOCH; that fixed value is
  applied only when building dependency wheels. Hypothesis data stays inside the
  isolated runtime. Installed plugin probes and UnRAR PATH are configured. CI now
  installs Poppler as well as Xvfb. The manifest explicitly requires retained RAR
  fixture bytes and subprocess support; baseline locks remain empty.
- Poppler was downloaded from the configured Ubuntu archive and unpacked locally,
  without system installation. Package hashes are in `poppler-tools/provenance.json`.
- `host-development-retry/` is a DEVELOPMENT check of 209 failed/tool-dependent
  cases. Its wheel was built from a patched extracted archive, not a new admitted
  source freeze. Do not confuse it with final candidate evidence. Tests are running
  against that wheel in integration-venv; do not replace it before the run ends.
- `build-host-frozen-v4` contains the newly committed host + CLI example candidates.
  Three additional test fixture corrections (unique provider name and verified OPF
  subjects) are currently uncommitted in final-sources/LiuXin-alpha. Validate and
  save these, rebuild, then assemble/admit the refreshed 122 candidates.
- Original broad failures/skips remain blockers until demonstrated resolved; the
  focused retry does not constitute a whole-host or public ecosystem pass.
