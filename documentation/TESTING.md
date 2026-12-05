# Testing

## BAL-003 worker tests

```bash
python3 -m unittest tests.test_worker_service -v
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

The worker tests use disposable SQLite databases, job trees and release
fixtures. They exercise a real bounded subprocess, HTTP server, concurrent
claims, cancellation/timeout/process-tree behavior and artifact validation.
When the host cannot create Bubblewrap namespaces or delegated cgroups, negative
tests verify execution fails closed. Production acceptance uses
`scripts/worker_production_acceptance.py`; infrastructure readiness is checked
before dependent job submissions, every mandatory probe must pass, and blocked
mandatory tests force overall failure while still producing a JSON report.

The original BAL-003 production-readiness baseline was 91/91 tests. Prod2
passed 96/96; the prod3 suite passes 101/101 tests, including focused trusted
command, empty artifact, cgroup event, unsafe-output and acceptance regressions.
The final BAL-003 regression suite passes 107/107 tests. New focused cases use the actual hardware
report shape (which intentionally has no top-level status), reject missing,
extra, malformed and contradictory seven-check reports, preserve the reference
suite's exact status/1,051 requirements, verify the service-wide RLIMIT policy,
and syntax-check the expanded errno/task/cleanup process probe.
On 2026-12-05, fresh protected v1.0.0 reference suites
passed on FluxBox and StoryAI with 1,051/1,051 assertions and zero failures on
Blender 4.5.17 LTS; both seven-check hardware suites also passed. These direct
protected-toolkit runs establish regression health, not `bal003-prod3` service
acceptance. Owner deployment is now complete, and both FluxBox and StoryAI passed all 31 mandatory production acceptance checks with zero failures and zero blocked checks.

For prod4, fresh protected runs again passed 1,051 assertions and 7/7 hardware
checks on both workers. The complete production client contains 31 mandatory
checks. A PID pass requires errno 11 from the bounded workload, positive job
`pids.events:max`, an exact requested `pids.max`, and complete child reaping.

## Full reference suite

```bash
python3 tests/run_reference_suite.py --blender /path/to/blender-4.5.17
```

The runner executes 15 reference test modules in separate headless Blender
processes, then runs `tests/integration_scene.py`. A process timeout, nonzero
exit status, missing report or failed report makes the suite fail.

Expected v1.0.0 baseline:

| Result | Count |
| --- | ---: |
| Reference module assertions | 1,032 |
| Integration assertions | 19 |
| Total checks | 1,051 |
| Expected failures | 0 |

The counts are read from the actual JSON reports. `suite_report.json` records
both totals and the measured Blender version; the 1,032 figure is not hard-coded
into pass/fail logic.

Reports and logs default to:

```text
output/reference_suite/
  suite_report.json
  test_<module>.json
  logs/suite/test_<module>.log
  logs/suite/integration_scene.log
  integration/
```

## Packaging, deployment and runner unit tests

```bash
timeout --kill-after=5s 60s python3 -m unittest discover \
  -s tests -p 'test_*.py' -v
```

The current local suite is 55 tests. It covers:

- deterministic packaging from `v1.0.0` Git objects, byte-identical rebuilds,
  manifest/tag/commit checks, trust-anchor mismatch and committed symlinks;
- malicious archives: extra, missing and tampered files, absolute paths,
  traversal, duplicates, links, special entries and version mismatch;
- isolated fixture install/activate/list/pinning/rollback/duplicate rejection,
  failed activation preserving `current`, and detection of missing/extra
  installed files;
- production operations rejecting non-root execution;
- runtime probe denial of edit/create/rename/delete/`current` replacement with a
  successful job-output write;
- version loading, configuration validation, source snapshot allowlisting,
  symlink rejection, remote digest equality, transfer-failure handling, strict
  Blender 4.5.17 parsing/enforcement, shared SSH options for SSH/rsync, installed
  job modes, release-context exports and bytecode suppression.

These are fixture tests. They are not a protected `/opt` installation and not a
dedicated runtime-identity test.

## Strict Blender version

The suite and acceptance wrappers default to exactly `Blender 4.5.17 LTS`. An
unexpected version is a failure, not a warning. The runner probes
`blender --version`, records the line and enforces the same requirement before
running a job. `BAL_REQUIRE_BLENDER_VERSION=4.5.17` is exported to child jobs.

## Protected installed jobs

After owner deployment, run tests against the installed code, not a staged copy:

```bash
python3 scripts/remote_test_runner.py \
  --worker fluxbox --job suite-installed \
  --release-version 1.0.0 \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json

python3 scripts/remote_test_runner.py \
  --worker storyai --job suite-installed \
  --release-version 1.0.0 \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json
```

Use `acceptance-installed` for the seven hardware checks. `--release-version`
must be exact; `current` is rejected. Integrity is verified before and after
every job and recorded in `run_manifest.json`. See
[DEPLOYMENT.md](DEPLOYMENT.md) for owner installation and runtime-identity
commands.

## Current hardware acceptance

```bash
/path/to/blender --background --factory-startup --python-exit-code 1 \
  --python tests/blender_acceptance.py
```

This is the current acceptance suite. It uses the MANIFOLD Boolean solver and
writes to `output/acceptance/acceptance_report.json` unless `BAL_OUTPUT_DIR` is
set. It checks geometry, Boolean validity, materials, FBX/GLB output, project
save and a CPU Cycles render.

## Historical scripts

`tests/blender_acceptance-v1.py`, `tests/blender_acceptance-v2.py`,
`tests/station_stress.py` and `tests/boolean_diagnostic.py` are labeled legacy
scripts. They are preserved but are not BAL-001 acceptance evidence. See
[LEGACY_TESTS.md](LEGACY_TESTS.md).

## Runtime identity probe

`tests/runtime_probe.py` is run as the dedicated unprivileged runtime user after
owner deployment. It attempts non-destructive writes against the installed
release, checks that the release inventory is unchanged, and verifies that job
output remains writable. Owner-run commands are in
[DEPLOYMENT.md](DEPLOYMENT.md#runtime-protection-probe). The mode-denial variant
is exercised in the local fixture suite; the actual `bal`-identity run was
executed on both workers and passed 13/13 denial checks on each. The production
probe report is written to
`/var/lib/blenderassetlab/jobs/probe/runtime_probe_report.json` on each worker.

## What is not verified

The suite verifies Blender geometry, files and renders programmatically. It does
not verify artistic quality or an Unreal Engine import. Unreal unit conversion
is documented only. The local unit suite does not prove production root
ownership, worker `/opt` deployment or the dedicated runtime identity; those
require owner-run evidence. Production acceptance is claimed for both workers
based on owner-run evidence: runtime permission probe 13/13, installed suite
1,051/1,051, acceptance 7/7, release integrity PASS before and after.

Production evidence was collected from both workers and retained under
`output/evidence/BAL-002/FluxBox/` and
`output/evidence/BAL-002/StoryAI/`. All ten JSON reports passed SHA-256
verification. Generated evidence remains excluded from Git.

Final local regression testing passed 55/55 tests in 1.978 seconds.
These results establish BAL-002 acceptance but do not establish complete
worker execution isolation, which remains within BAL-003.
