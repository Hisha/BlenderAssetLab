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
