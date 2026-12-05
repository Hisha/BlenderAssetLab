# Changelog

## Unreleased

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
