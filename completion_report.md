# BAL-002 Completion Report

**Assignment:** Versioned toolkit deployment and protection
**Result:** Implemented, verified in unprivileged fixtures, and **deployed to
production on both workers**. Production deployment was performed by the owner
with root privileges; the agent did not execute `sudo` or modify either worker.
Nothing was committed, pushed, tagged or published.

## 1. What changed

| Area | Files |
| --- | --- |
| Blender requirement | `assetlab/environment.py` |
| Deterministic packaging | `assetlab/release.py`, `scripts/bal_release.py` |
| Install/activate/rollback | `assetlab/deployment.py`, `scripts/baladmin.py` |
| Remote hardening | `assetlab/remote.py` (SSH/rsync options, transfer digest, installed jobs, release verification, bytecode redirect) |
| Test runners | `tests/run_reference_suite.py`, `tests/blender_acceptance.py` (strict Blender 4.5.17, release context) |
| Tests/probe | `tests/test_release_tooling.py`, `tests/runtime_probe.py`, `tests/test_remote_runner.py` |
| Documentation | `documentation/DEPLOYMENT.md` (new), `RELEASE.md`, `REMOTE_EXECUTION.md`, `TESTING.md`, `SETUP.md`, `LIMITATIONS.md`, `README.md`, `CHANGELOG.md` |

Packaging reads allowlisted blobs from committed Git objects, never the working
tree. The allowlist is `VERSION`, `README.md`, `AGENTS.md`, `CHANGELOG.md`,
`assetlab/`, `references/`, `tests/` and `documentation/`. Installation requires
root, a trusted manifest digest, validated staging, verification and atomic
publication. Existing versions are never overwritten. Activation and rollback
select exact verified versions and replace only a root-owned `current` symlink.

## 2. Approved package

Built from `v1.0.0` at commit `254e1e5859570ebec1c48be3711a76ae45fae308`:

| Field | Value |
| --- | --- |
| Files / payload | 56 / 523,729 bytes |
| Archive SHA-256 | `0550d77c226e8e3f974d1a83cc1bd637884c545ea033c19d2f45bec45975625c` |
| Manifest SHA-256 | `09cd00c28a87a1f267e23442d1fcf3b8e682a9ab59ace829111c71361585819f` |
| Content digest | `872982d2221b091b14c3c76ecdb29b9de639dccbf8d6e335e34664631a921cb3` |
| Required Blender | 4.5.17 LTS |

Two independent builds produced byte-identical archive and manifest bytes.
`bal_release.py verify` returned `PASS` (exit 0) with the digest above. Evidence:
`output/releases/`, `output/release_build.json`, `output/release_verify.json`.

## 3. Local verification

```bash
timeout --kill-after=5s 180s python3 -m unittest discover \
  -s tests -p 'test_*.py' -v
```

Actual result: **55 tests, OK, exit 0** (1.868 s). Log:
`output/local_unit_tests_bal002.log`.

Coverage includes deterministic rebuilds, tag/commit identity, trust-anchor
mismatch, committed symlinks, malicious archives (extra/missing/tampered,
absolute, traversal, duplicate, symlink, special, version mismatch), fixture
install/activate/list/duplicate rejection, failed activation preserving
`current`, exact pinning, rollback, missing/extra installed files, non-root
production rejection, mode-based runtime probe denial and job-output write,
strict Blender parsing, transfer failure, source symlink rejection and shared
SSH options.

## 4. Remote fixture evidence (not production)

An unprivileged v1.0.0 release was installed into a disposable prefix on each
worker:

```text
/home/smithkt/.cache/blenderassetlab/fixtures/bal-v1.0.0/prefix
```

`baladmin.py install --allow-unprivileged-fixture` required the trusted manifest
digest and reported 56 files, then activation and `verify-prefix` returned
`PASS`. The installed tree was made read-only for the probe. It is owned by
`smithkt`, so this is **not** a protected production deployment.

Commands (run locally; worker names resolve through `config/workers.json`):

```bash
python3 scripts/remote_test_runner.py --worker fluxbox --job suite-installed \
  --release-version 1.0.0 \
  --release-root /home/smithkt/.cache/blenderassetlab/fixtures/bal-v1.0.0/prefix \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --output-dir output/remote

python3 scripts/remote_test_runner.py --worker storyai --job suite-installed \
  --release-version 1.0.0 \
  --release-root /home/smithkt/.cache/blenderassetlab/fixtures/bal-v1.0.0/prefix \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --output-dir output/remote
```

The same form with `--job acceptance-installed` ran the hardware suite.

| Worker | Job | Result | Evidence |
| --- | --- | --- | --- |
| FluxBox | suite-installed | PASS, 1,051 assertions (1,032 + 19), 0 failures | `output/remote/20261204T134835Z-7259bc1f/` |
| StoryAI | suite-installed | PASS, 1,051 assertions (1,032 + 19), 0 failures | `output/remote/20261204T135011Z-bf1fb24a/` |
| FluxBox | acceptance-installed | PASS, 7/7 checks, 3.58 s | `output/remote/20261204T135109Z-8b950840/` |
| StoryAI | acceptance-installed | PASS, 7/7 checks, 2.91 s | `output/remote/20261204T135143Z-6b864d43/` |

All four runs reported Blender 4.5.17 LTS, exact release version/commit, exit
code 0 and release integrity `PASS` before and after. Acceptance checks passed:
Geometry Creation, Boolean Operations (MANIFOLD), Material Assignment, FBX
Export, GLB Export, Blender Project Save and Cycles CPU Render.

The runtime probe ran against the read-only fixture on both workers:

| Worker | Probe result | Details |
| --- | --- | --- |
| FluxBox | PASS, uid 1000 (`smithkt`) | 13/13 denial checks, inventory unchanged, output write allowed |
| StoryAI | PASS, uid 1000 (`smithkt`) | 13/13 denial checks, inventory unchanged, output write allowed |

Evidence: `output/evidence/runtime_probe_{fluxbox,storyai}_fixture.json` (re-run
after the manifest-digest fix). These are mode-denial fixture tests, **not**
dedicated-identity tests.

### Defect found and corrected

The first installed suite run on both workers correctly returned `FAIL`: release
verification found unexpected `__pycache__` files in the installed tree. Blender
ignored the bytecode-suppression environment sufficiently to write `.pyc` files.
The runner now exports `PYTHONPYCACHEPREFIX` into job output; the release digest
stayed unchanged in all subsequent runs. The failing runs are retained as
evidence that post-job integrity verification rejects an unexpected file
(`output/remote/20261204T131452Z-7389c3a0/` and
`output/remote/20261204T131452Z-e2f8595f/`).

A second defect was found during installed-job regression testing: the remote
release verifier did not return `manifest_sha256`, so the runner's
`before["manifest_sha256"]` comparison raised `KeyError`. The verifier now
computes the manifest digest independently from the actual remote
`RELEASE_MANIFEST.json` and returns it; the runner validates the required fields
(`version`, `commit`, `file_count`, `content_digest_sha256`, `archive_sha256`,
`manifest_sha256`) and compares the digest against the trusted local expected
value. Missing, malformed or mismatched fields cause an explicit failure. A
regression test class (`RemoteVerifyManifestDigestTests`) covers the defect.

## 5. Production deployment (owner-run, both workers)

Production deployment was performed by the owner with root privileges on both
workers. The agent did not execute `sudo` or modify either worker.

### 5.1 Production layout

| Path | Owner | Mode | Purpose |
| --- | --- | --- | --- |
| `/opt/blender/4.5.17/blender` | root | 0755 | Blender 4.5.17 LTS executable |
| `/opt/blenderassetlab/versions/1.0.0/` | root | 0755 | Installed toolkit release |
| `/opt/blenderassetlab/current` | root | symlink | Active release (`versions/1.0.0`) |
| `/opt/blenderassetlab/admin/` | root | 0700 | Root-only administration tooling |
| `/usr/local/lib/blenderassetlab/runtime_probe.py` | root | 0644 | Readable runtime probe |
| `/opt/blenderassetlab/probe-fixture/` | root | 0755 | Disposable root-owned probe fixture |
| `/var/lib/blenderassetlab/` | root:baljobs | 0750 | Runtime parent directory |
| `/var/lib/blenderassetlab/jobs/` | bal:baljobs | 0750 | Writable job output |
| `/var/lib/blenderassetlab/cache/` | bal:baljobs | 0750 | Writable cache |

The dedicated runtime identity is `bal` (UID 997, GID 998 `baljobs`), a system
account with no sudo privileges and no deployment credentials.

### 5.2 Production verification results

| Worker | Suite | Acceptance | Probe | Integrity |
| --- | --- | --- | --- | --- |
| FluxBox | 1,051/1,051 | 7/7 | 13/13 | PASS before and after |
| StoryAI | 1,051/1,051 | 7/7 | 13/13 | PASS before and after |

Both workers reported Ubuntu 22.04.5 LTS, Blender 4.5.17 LTS, BlenderAssetLab
v1.0.0, dedicated runtime account `bal` (UID 997, GID 998 `baljobs`), no sudo
privileges, runtime permission protection 13/13 passed, reference and integration
assertions 1,051/1,051 passed, hardware acceptance 7/7 passed, release inventory
56 files unchanged after testing, and final release integrity verification PASS.

### 5.3 Production evidence collection

Production evidence was collected from both workers and retained under
`output/evidence/BAL-002/FluxBox/` and
`output/evidence/BAL-002/StoryAI/`. All ten JSON reports passed SHA-256
verification. Generated evidence remains excluded from Git.

Each worker's evidence directory contains:

- runtime_probe_report.json
- runtime_write_probe.json
- suite_report.json
- acceptance_report.json
- release_integrity.json
- SHA256SUMS

The original production reports remain unchanged on both workers.
Final local regression testing passed all 55 tests in 1.978 seconds.

**Final BAL-002 acceptance: PASS.**

## 6. Verified vs. not verified

- **Verified by execution:** local 55-test suite; deterministic package build and
  verify; unprivileged fixture install/activate/verify on both workers; installed
  fixture suite (1,051 each) and acceptance (7/7 each) with before/after
  integrity; mode-based runtime probe on both workers; production runtime
  permission probe (13/13 each); production installed acceptance (1,051/1,051
  suite and 7/7 acceptance each) executed as `bal`.
- **Verified by inspection:** Git tag/commit identity; v1.0.0 package inventory;
  archive and manifest rules; deployment parent/root ownership checks in code;
  documentation and ignore coverage.
- **Verified by administrator:** production JSON reports collected from both
  workers into `output/evidence/BAL-002/`. All ten JSON reports passed
  SHA-256 verification. Final local regression tests passed 55/55.
  The original v1.0.0 tag and reference implementation remain unchanged.
- **Not claimed:** commit/tag/publication, daemon/service creation, worker
  sandboxing or full remote job isolation (BAL-003).

## 7. Boundaries honored

No `sudo`, account change, system package installation, Git commit/push/tag,
GitHub publication or original SpaceAssetLab modification was performed by the
agent. Remote changes were limited to the isolated fixture and run workspaces
under `~/.cache/blenderassetlab/`. No orphaned test processes were left running.

# BAL-001 Completion Report

**Assignment:** Repository foundation and portable toolkit
**Result:** Complete. Both workers independently pass the unchanged reference suite
(1,032 module + 19 integration = 1,051 checks, zero failures) and the current
hardware acceptance suite. Nothing was committed, pushed, tagged or published.

## 1. What changed

| Area | Files |
| --- | --- |
| Version source | `VERSION` (`1.0.0`), `assetlab/__init__.py`, `assetlab/version.py` |
| Path/output support | `assetlab/paths.py`; migrated defaults in `tests/references/_helpers.py`, `tests/run_reference_suite.py`, `tests/integration_scene.py`, `references/{export,validation,rendering}.py`, `references/README.md` |
| Remote runner | `assetlab/remote.py`, `scripts/remote_test_runner.py`, `config/workers.example.json` |
| Runner tests | `tests/test_remote_runner.py`, `tests/remote_job_probe.py` |
| Acceptance | `tests/blender_acceptance.py` (current, MANIFOLD); `-v1`, `-v2`, `station_stress.py`, `boolean_diagnostic.py` labeled legacy |
| Metadata/docs | `README.md`, `CHANGELOG.md`, `.gitignore`, `documentation/{SETUP,TESTING,REMOTE_EXECUTION,RELEASE,LIMITATIONS,LEGACY_TESTS,IMPORT_INVENTORY}.md`, `progress.md` |
| Instructions | `AGENTS.md` title/paths updated to BlenderAssetLab; safety/validation rules retained |

No modeling algorithm changed. The 15 reference tests and 12 modeling reference
modules are byte-identical to the pre-edit inventory; only path/output defaults
and legacy labels changed in the remaining reference and test infrastructure.
The pre-edit SHA-256 inventory of all 39 imported files is recorded in
`documentation/IMPORT_INVENTORY.md`.

Behavioral fixes made during migration were limited to portability:

- Replaced required `~/SpaceAssetLab` and host-specific output paths with
  repository-relative defaults plus `BAL_OUTPUT_DIR` / `--output-dir`.
- Fixed the remote runner's parsing of OpenSSH warning output, added the
  `assetlab/` package to the staged snapshot, and exported `BLENDER` /
  `BAL_OUTPUT_DIR` before the `timeout` wrapper so the acceptance command
  expands correctly.

## 2. Environment

- Laptop checkout: `/home/smithkt/git/BlenderAssetLab`
- Workers: `smithkt@192.168.10.26` (FluxBox), `smithkt@192.168.10.23` (StoryAI)
- Blender on both workers: `$HOME/.local/bin/blender`, **Blender 4.5.17 LTS**
- Laptop Blender is 5.2.1, so no local Blender run is used as evidence.
- CPU-only; no installation, sudo, Docker, daemon or new network service.

## 3. Actual commands and results

### 3.1 Runner unit tests (laptop)

```bash
timeout --kill-after=5s 60s python3 -m unittest discover \
  -s tests -p 'test_remote_runner.py' -v
```

Result: **13 tests, OK, exit 0** (0.223 s). Log: `output/local_unit_tests.log`.

### 3.2 Full reference suite, staged snapshot, per worker

```bash
python3 scripts/remote_test_runner.py --worker fluxbox --job suite --output-dir output/remote
python3 scripts/remote_test_runner.py --worker storyai --job suite --output-dir output/remote
```

| Worker | Runner exit | Suite result | Module asserts | Integration asserts | Total | Failures | Blender | Duration |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |
| FluxBox | 0 | PASS | 1,032 | 19 | **1,051** | 0 | 4.5.17 LTS | 48.8 s |
| StoryAI | 0 | PASS | 1,032 | 19 | **1,051** | 0 | 4.5.17 LTS | 35.6 s |

16/16 groups passed on each worker (15 module groups + integration). Per-module
assertion counts (FluxBox): primitives 43, mesh_creation 41, transformations 42,
beveled_geometry 34, extrusion 60, boolean_operations 49, curves 57, modifiers
77, geometry_nodes 38, materials 114, camera_lighting 90, rendering 71,
uv_mapping 80, validation 140, export 96; integration 19.

### 3.3 Current hardware acceptance, isolated output, per worker

```bash
python3 scripts/remote_test_runner.py --worker fluxbox --job acceptance --output-dir output/remote
python3 scripts/remote_test_runner.py --worker storyai --job acceptance --output-dir output/remote
```

| Worker | Runner exit | Checks | Failures | Blender | Threads | Duration |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| FluxBox | 0 | 7/7 | 0 | 4.5.17 LTS | 32 | 3.903 s |
| StoryAI | 0 | 7/7 | 0 | 4.5.17 LTS | 32 | 2.882 s |

Checks passed on both: Geometry Creation, Boolean Operations (MANIFOLD), Material
Assignment, FBX Export, GLB Export, Blender Project Save, Cycles CPU Render.

### 3.4 Runner failure and isolation tests

```bash
# Controlled failing command -> exit code 7 propagated
python3 scripts/remote_test_runner.py --worker fluxbox --job command \
  --command "python3 tests/remote_job_probe.py --label failure_propagation_final --exit-code 7"
# -> runner exit 7, manifest status FAIL

# Second, distinct job on the other worker
python3 scripts/remote_test_runner.py --worker storyai --job command \
  --command "python3 tests/remote_job_probe.py --label distinct_job_final --exit-code 0"
# -> runner exit 0, manifest status PASS

# Invalid worker / missing config -> exit 2
python3 scripts/remote_test_runner.py --worker no-such-worker --job suite
python3 scripts/remote_test_runner.py --config /tmp/opencode/does-not-exist.json --worker fluxbox --job suite

# Unavailable host -> nonzero (SSH 255), ERROR manifest, no partial success
python3 scripts/remote_test_runner.py --config /tmp/opencode/bal-unavailable.json \
  --worker unreachable --job command --command "true"
# -> runner exit 255, manifest status ERROR
```

Both command jobs ran in separate remote workspaces and separate local
directories, and each wrote its own marker into its isolated `BAL_OUTPUT_DIR`
(`output/command_probe/<label>.json`). This confirms distinct job directories and
result collection. Logs: `output/local_runner_negative_tests.log`.

### 3.5 Source snapshot digest

Staged allowlist for every run: `VERSION`, `assetlab/`, `references/`, `tests/`
(46 files). The deterministic SHA-256 tree digest for the final code was
independently recomputed and matches every final manifest:

```text
39b129fbd3e40a6ca09aee42c6c3dedeaa84c44a70fa8bcbceacbbd5441f6b61
```

Each `run_manifest.json` records the digest, file count, requested/resolved
Blender, actual Blender version, remote workspace, timeouts, exit code, timings
and log paths. The runner never uses an existing SpaceAssetLab checkout and never
performs broad remote cleanup; each run gets a unique workspace under
`~/.cache/blenderassetlab/runs/<run-id>/`.

## 4. Evidence paths (ignored output directory)

| Evidence | Path |
| --- | --- |
| FluxBox suite (final) | `output/remote/20261204T120846Z-1ac4884a/` |
| StoryAI suite (final) | `output/remote/20261204T120937Z-a47dbdfe/` |
| FluxBox acceptance (final) | `output/remote/20261204T121015Z-6d063c39/` |
| StoryAI acceptance (final) | `output/remote/20261204T121026Z-2a8c5880/` |
| FluxBox failure propagation | `output/remote/20261204T121038Z-fde9083b/` |
| StoryAI distinct job | `output/remote/20261204T121045Z-ff4c9670/` |
| Unavailable host (ERROR) | `output/remote/20261204T121045Z-b0cdd6d9/` |
| Unit-test log | `output/local_unit_tests.log` |
| Negative-test log | `output/local_runner_negative_tests.log` |

Each run directory contains `run_manifest.json`, `logs/` and the retrieved
`output/` (suite report, per-module JSON, logs, integration artifacts, or
acceptance report plus `.blend`/`.fbx`/`.glb`/`.png`). The suite report is at
`output/remote/<run>/output/reference_suite/suite_report.json`; the acceptance
report at `output/remote/<run>/output/acceptance/acceptance_report.json`.

## 5. Repository and secret inspection

- `git status`: no commits exist (unborn `main`); all deliverables are untracked
  source. No staged files (`git diff --cached` empty).
- Ignored: `config/workers.json`, `output/`, and `__pycache__/`. Generated
  assets, reports, logs, renders, `.blend`/`.fbx`/`.glb`/`.png` and caches are
  excluded by `.gitignore`; test source and the tracked probe fixture remain
  visible.
- Secret scan across source (`PRIVATE KEY`, `password`, `api_key`, `secret`)
  found no matches. The example config contains only non-secret host/user/Blender
  fields; the local `config/workers.json` is ignored.
- No developer-specific absolute path is required by source; the only
  `/home/...` strings are synthetic test fixtures (`/home/tester`).
- No local or remote test processes remained after the runs.

## 6. Legacy scripts and diagnostics

- `tests/blender_acceptance.py` is the current acceptance suite and uses the
  MANIFOLD solver.
- `tests/blender_acceptance-v1.py`, `tests/blender_acceptance-v2.py`,
  `tests/station_stress.py` and `tests/boolean_diagnostic.py` are labeled LEGACY
  in their module docstrings and documented in `documentation/LEGACY_TESTS.md`.
  They were preserved, not removed, and were **not** run.
- `station_stress.py` is intentionally not run: it is resource-heavy (millions of
  faces and a 4K render) and is not part of BAL-001 acceptance.

## 7. Verified vs. not verified

- **Verified by execution:** runner unit tests; full 1,051-check suite on both
  workers; current acceptance on both workers; failure propagation (exit 7),
  distinct job directories/results, invalid-config handling (exit 2) and
  unavailable-host handling (exit 255); final snapshot digest reproducibility;
  no orphaned processes.
- **Verified by inspection:** `.gitignore` coverage, Git status/staged state,
  secret/path scans, legacy labels, MANIFOLD-only policy, pre/post source hashes.
- **Not verified:** local Blender execution (laptop has 5.2.1, not 4.5.17);
  legacy scripts and stress diagnostics (not run); Unreal Engine import (unit
  scale 1 m = 100 cm is documented only, not tested in Unreal); no publication or
  deployment.

## 8. Remaining risks and limitations

- Remote execution requires pre-existing noninteractive SSH and `rsync`; the
  runner manages no credentials or services.
- Remote workspaces are intentionally retained for inspection; cleanup is manual
  and must target a specific run directory. No broad cleanup is performed.
- The staged snapshot excludes `README.md`, `CHANGELOG.md`, `documentation/` and
  `config/`; this is intentional so only executable source and tests are
  transferred. It includes `assetlab/` because the suite imports it.
- No license has been selected; distribution requires owner approval.
- BLENDER on the workers is selected explicitly per config; the runner records the
  actual version rather than assuming it.

## 9. Boundaries honored

No commit, push, tag, release, GitHub change, installation, sudo, daemon or
worker service. No original SpaceAssetLab files or shared storage were modified.
The only remote cleanup was removal of the temporary `/tmp/bal001-baseline`
staging artifact created during this task; per-run workspaces were left intact.
