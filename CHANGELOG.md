# Changelog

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
