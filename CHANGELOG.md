# Changelog

## Unreleased

- Completed BAL-003 production deployment on FluxBox and StoryAI using
  bal003-prod4. Both workers passed all 31 mandatory production checks,
  with zero failures, zero blocked checks and exit status 0.
- Final acceptance-client corrections and local process-control fixture
  adjustments bring the complete local regression suite to 107/107 PASS.
- Both production services are active, enabled at boot and bound exclusively
  to loopback. Final production evidence is collected and checksum-verified.
- Protected toolkit v1.0.0 remains unchanged. BAL-004 client integration
  is the next assignment.

- Implemented the BAL-003 persistent remote Blender worker: authenticated
  versioned HTTP API, SQLite queue/state machine, configurable concurrency,
  cancellation/timeouts/restart recovery, exact release verification, safe
  inputs/logs/checksummed artifacts, explicit retention cleanup and structured
  errors.
- Added a fail-closed Bubblewrap backend for submitted Blender Python with
  mount/PID/user/network namespaces, dropped capabilities and CPU/memory/process/
  file/wall limits. Missing namespace support disables submitted scripts rather
  than falling back to unsandboxed execution.
- Added example configuration, hardened systemd unit, OpenAPI schema, deployment/
  security/API documentation, a minimal smoke client and deterministic Blender
  demo with independent artifact validation.
- Added 24 BAL-003 automated tests; the combined local suite passes 79 tests and
  retains all 55 BAL-002 regressions. Unprivileged API/Blender smoke tests passed
  on FluxBox and StoryAI; production service/sandbox deployment remains pending
  owner approval because Bubblewrap is not installed on the workers.
- Production-readiness hardening adds a size-capped tmpfs for all job-writable
  storage, delegated per-job cgroup-v2 memory/pids enforcement, cgroup-wide
  termination, race-resistant artifact downloads, hardlink rejection and
  stricter fail-closed capability reporting.
- Added a machine-readable production acceptance client and deterministic
  allowlisted service-code snapshot/inventory tooling. Final local regressions
  pass 91/91; fresh reference suites pass 1,051/1,051 on both workers.
- Corrected the first BAL-003 production deployment for Ubuntu 22.04
  Bubblewrap 0.6.1 by replacing its unsupported `--size` argument with an outer
  private size-bounded tmpfs, retaining all systemd namespace restrictions and
  fail-closed behavior.
- Corrected cgroup-v2 delegation initialization for the no-internal-process
  rule, added real controller/limit readiness probes and sanitized diagnostics,
  and retained aggregate memory/PID enforcement plus cgroup-wide cleanup.
- Corrected production acceptance API envelopes and failure handling: readiness
  gates dependent jobs, mandatory BLOCKED tests fail overall, enforcement tests
  require execution evidence, and handled failures still write JSON reports.
  The expanded local suite passes 96/96; protected toolkit regressions pass
  1,051/1,051 and 7/7 on both workers. `bal003-prod2` is built but not deployed.
- Prepared `bal003-prod3`: fix trusted Bubblewrap command construction, retain
  metadata on artifact collection failure, accept legitimate empty files while
  specifically rejecting unsafe nodes, capture cgroup memory/PID/cleanup
  counters, and require exact enforcement/report evidence in production
  acceptance. The permanent unit uses `ProcSubset=all`; 101/101 local tests and
  fresh 1,051/1,051 plus 7/7 runs pass on both workers. Production acceptance
  remains owner-executed and is not claimed.
- Prepared `bal003-prod4` for the final two prod3 failures. Hardware acceptance
  now validates its real seven-test schema without requiring the reference
  suite's top-level status. Per-job cgroup `pids.max` is authoritative while
  UID-wide `RLIMIT_NPROC` uses the fixed administrator service ceiling; the
  process probe records errno/task/cleanup evidence and acceptance requires a
  positive cgroup max event. Local regressions pass 106/106 and protected
  1,051-assertion plus 7/7 runs pass on both workers.

- Added deterministic release packages built from committed Git objects with a
  strict allowlist, SHA-256 inventory, content digest and sidecar manifest.
- Added archive verification that rejects tampering, missing/extra files,
  absolute paths, traversal, duplicate paths, symlinks, hardlinks and special
  entries, with an owner-supplied manifest digest as the trust anchor.
- Added owner-reviewable install, activate, list, exact-version pin, verify and
  rollback tools for `/opt/blenderassetlab`, using validated staging, atomic
  publication, root ownership and duplicate-version rejection.
- Added fixture-mode deployment tests and a non-destructive runtime protection
  probe for a dedicated unprivileged runtime identity.
- Hardened the remote runner: SSH options shared by rsync/SSH, post-transfer tree
  digest verification, symlink and special-file rejection, strict Blender 4.5.17
  enforcement, installed-job modes, before/after release integrity verification,
  release metadata in manifests, and bytecode caches redirected to job output.
- Added deployment, rollback and security documentation. `v1.0.0` remains
  unchanged; this work is unreleased until owner approval.
- Production deployment completed on both workers (FluxBox and StoryAI):
  Blender 4.5.17 LTS at `/opt/blender/4.5.17/blender`, toolkit at
  `/opt/blenderassetlab/versions/1.0.0`, active symlink
  `/opt/blenderassetlab/current`, root-only admin at
  `/opt/blenderassetlab/admin` (mode 0700), runtime probe at
  `/usr/local/lib/blenderassetlab/runtime_probe.py`, protected disposable fixture
  at `/opt/blenderassetlab/probe-fixture`, writable jobs at
  `/var/lib/blenderassetlab/jobs` and writable cache at
  `/var/lib/blenderassetlab/cache`.
- Production runtime permission probe passed 13/13 on both workers; installed
  acceptance procedures passed 1,051/1,051 suite and 7/7 acceptance on both
  workers, executed as `bal` (UID 997, GID 998 `baljobs`), with release integrity
  `PASS` before and after.
- Corrected `documentation/DEPLOYMENT.md` to the actual production layout, fixed
  staging instructions to use unique `mktemp` directories with `rsync -R` and
  bytecode-cache exclusion, documented the admin directory root-owned mode 0700
  and privileged-shell working-directory entry, and provided administrator
  commands to collect actual production JSON reports into local
  `output/evidence/` directories.

## 1.0.0 — 2026-12-04

- Migrated the SAL-001 reference toolkit into BlenderAssetLab without changing
  modeling behavior.
- Added `VERSION` as the single authoritative version source, read through
  `assetlab.version`.
- Made toolkit, test and demonstration output repository-relative with
  `BAL_OUTPUT_DIR` / `--output-dir` overrides.
- Removed required developer-home and original SpaceAssetLab paths.
- Added a laptop-side SSH/rsync remote test runner with staged snapshots,
  isolated per-run workspaces, timeouts, exit-code propagation, logs, retrieved
  reports and run manifests.
- Added runner unit tests and a controlled remote failure-probe fixture.
- Added documentation, ignore rules and release guidance.
- Labeled historical acceptance and diagnostic scripts. The current hardware
  acceptance script uses the MANIFOLD Boolean solver; historical versions are
  not acceptance evidence.
- Preserved the 15 reference modules, their public APIs and the 1,051-check
  baseline semantics.
