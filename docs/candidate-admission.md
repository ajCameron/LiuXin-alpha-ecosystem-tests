# Preparing ecosystem candidates

The reviewed inventory still contains 124 distributions. Torrent and its worker
remain private, so this work stops before a complete public baseline. Public
candidate preparation defaults to the six permitted repositories (122
distributions) and rejects explicitly selecting a private repository. It does
not read or copy torrent source. The full inventory and its incomplete baseline
remain intact.
The public runner also refuses pinned replay, lock resolution and latest-release
resolution while the complete inventory contains private repositories.

Candidate preparation checks release inputs; only the published runner and a
successful pinned replay establish ecosystem compatibility. Local admission is
never evidence of that pass. TestPyPI trusted publishers still need registering
for each owning repository's `candidate.yml` and `testpypi` environment.

## Freeze and build

Start from committed source snapshots containing the reviewed current work.
Preserve the original working trees. Initialize the host's pinned data submodule.
Every owning repository must have a commit, including newly initialized projects.
The builder rejects uncommitted or untracked source changes.

Install Python 3.14 and the tools in `requirements-release.txt`. Native builds
also require Rust/Cargo. Use Linux x86_64, matching the initial runner platform.

```sh
python3.14 -m pip install -r requirements-release.txt
python3.14 scripts/build_ecosystem_candidates.py \
  --sources /path/to/frozen-repositories --output /tmp/candidate-build
python3.14 scripts/check_ecosystem_artifacts.py \
  --manifest ecosystem/manifest.json \
  --candidate /tmp/candidate-build/candidate.json \
  --artifacts /tmp/candidate-build/artifacts --output /tmp/candidate-admission
```

Both commands accept repeatable `--repository REPOSITORY` arguments for permitted
owning repositories. Admission records that scope and whether it covers the
complete inventory. The permitted default scope is deliberately incomplete.
Outputs must be new directories; failed logs and previous evidence are retained.

The builder runs an owning repository's `scripts/prepare_release_source.py`, when
present, to stage deterministic fixtures. It constructs the sdist first and then
builds the wheel from that exact extracted archive. Build logs and SHA256 hashes
are retained per distribution.

`candidate.json` records schema version 1, the manifest fingerprint, and packages
keyed by normalized distribution name. Each package records `repository`,
`project`, `source_commit`, `version`, and its wheel/sdist `artifacts` containing
`filename` and `sha256`. Hosts with packaged data also record `fixture_revisions`.

Admission checks identities, interpreter/platform tags, metadata and entry-point
parity, retained hashes, archive paths, every owned suite path, and the required
fixture/environment paths. Its status is `admitted`, never `passed`, and its
evidence is rejected by the production gate verifier.

## Owning-repository packaging

- Ports generate their loader ZIPs before building and include them in matching
  sdists. Runtime integration tests consume these retained ZIPs.
- The provider standard distribution includes the canonical shared provider suite
  staged under `tests/providers`; Gutenberg includes its independent tests.
- Host archives include their pinned data, scripts, source checks and a generated
  `source-provenance.json`. Git-dependent checks use its tracked-file inventory
  in archives and actual Git state in checkouts.
- Rust archives include the pinned host test helper. `--installed-host` requires
  installed host/SDK APIs without adding checkout paths. Existing checkout options
  remain available for implementation development.

Run tests extracted from these archives against isolated installed wheels before
publishing. Resolve missing fixtures, collection failures and unsupported test
prerequisites in their owning repositories. Do not turn them into exclusions.

`scripts/install_ecosystem_tools.py --output /tmp/ecosystem-tools` installs the
checksum-pinned UnRAR decoder and the six engine prerequisites listed in
`ecosystem/tools.json`. UnRAR is built from the reviewed official source with
`make`; the other downloads and executables are checked against retained hashes.
Set the printed environment variables when running locally. The workflow exports
them and retains provenance alongside test evidence. `--cache` accepts previously
downloaded archives while still checking their hashes; `--decoder-only` installs
just UnRAR. Five tests requiring native Windows handles remain owned by the
compression repository's Windows lane and are explicitly outside the Linux lane.

## Retain, publish, and verify

Owning repositories provide a manual `candidate.yml` workflow. Supply the full
immutable ecosystem-tools commit as `ecosystem_ref`; `publish` defaults to false.
It retains builds and admission evidence for 90 days. Publishing uses the
`testpypi` environment and a TestPyPI trusted publisher configured for the owning
repository's workflow. Each distribution name needs publisher authorization.
The SDK additionally preserves its existing version-tag/main-ancestry guard.

The workflow validates the retained files again before copying them to its upload
directory. It checks for conflicting filenames/hashes before retrying publication,
then downloads the served files and verifies their hashes. There is no production
index input. Missing publisher configuration is an external prerequisite, not a
reason to bypass authentication or substitute a local ecosystem pass.

The same checks can be run locally:

```sh
python3.14 scripts/prepare_ecosystem_upload.py \
  --manifest ecosystem/manifest.json \
  --candidate /tmp/candidate-build/candidate.json \
  --admission /tmp/candidate-admission/report.json \
  --artifacts /tmp/candidate-build/artifacts --output /tmp/candidate-upload
python3.14 scripts/prepare_ecosystem_upload.py \
  --candidate /tmp/candidate-build/candidate.json --check-index --allow-missing
# After the owning publisher uploads these exact files:
python3.14 scripts/prepare_ecosystem_upload.py \
  --candidate /tmp/candidate-build/candidate.json --check-index
```

Keep unused intended versions. If an occupied version does not contain the
intended retained files, allocate the next unused prerelease number (or patch
version for final versions) and update exact consumer pins together. Never
replace an already-published release with different bytes.

Completing a published baseline is deferred under the current privacy decision.
For a future authorized complete inventory, use `--lane pinned --index testpypi
--resolve-lock` with the reviewed version inventory. Review the successful
`resolved-lock.json`, adopt it as the baseline, and replay without `--resolve-lock`.
Run `verify_ecosystem_gate.py` against the replay and retained distributions.
Only that result completes the first baseline. Production PyPI publication and
repository-wide publisher enforcement remain separate work.
