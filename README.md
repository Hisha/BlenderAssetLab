# BlenderAssetLab

BlenderAssetLab v1.0.0 is the portable successor to the SAL-001 reference
toolkit. It contains 15 verified Blender 4.5.17 LTS reference modules, their
independent headless tests, an integration scene, release tooling, a laptop-side
remote test runner and the unreleased BAL-003 worker-service implementation.

## Requirements

- Blender **4.5.17 LTS** for running the reference suite.
- Python 3.8 or newer for the suite wrapper and remote runner.
- `ssh` and `rsync` for remote execution.
- CPU Cycles only for rendering. No GPU device is required or supported.

The local Blender executable is selectable with `--blender`, the `BLENDER`
environment variable, or `PATH`. No source file requires a developer home
directory.

## Layout

```text
VERSION                  single authoritative version source
assetlab/                version, path and remote-runner support code
references/              15 reusable Blender modules and their index
tests/references/        15 independent Blender test modules
tests/integration_scene.py
tests/run_reference_suite.py
tests/blender_acceptance.py   current hardware acceptance suite
tests/blender_acceptance-v1.py, -v2.py  labeled historical scripts
tests/runtime_probe.py   unprivileged runtime protection probe
scripts/remote_test_runner.py
scripts/bal_release.py   deterministic release builder/verifier
scripts/baladmin.py      owner-reviewable install/activate/rollback CLI
config/workers.example.json
config/worker.example.json  persistent worker configuration
deployment/             systemd service definition
examples/               deterministic worker asset demo
documentation/
```

## Quick start

```bash
# Full reference suite plus integration scene on one machine
python3 tests/run_reference_suite.py --blender /path/to/blender-4.5.17

# One module test
/path/to/blender --background --factory-startup --python-exit-code 1 \
  --python tests/references/test_primitives.py
```

Generated files default to `output/`. Use `--output-dir` or
`BAL_OUTPUT_DIR` to choose a separate output directory. The suite writes
`output/reference_suite/suite_report.json`.

Expected baseline for v1.0.0 is **1,032 module assertions + 19 integration
assertions = 1,051 checks**, with zero failures, per worker. The suite summary
prints the measured counts; it does not invent them.

## Remote execution

Create a local, ignored worker configuration from the example, then run:

```bash
cp config/workers.example.json config/workers.json
python3 scripts/remote_test_runner.py --worker fluxbox --job suite
python3 scripts/remote_test_runner.py --worker storyai --job acceptance
```

Each run stages an allowlisted source snapshot, transfers it to a unique
isolated remote workspace, verifies the transferred digest, captures logs,
retrieves reports, and writes `run_manifest.json` with the snapshot digest,
actual Blender version and exit code. Installed jobs run an exact version under
`/opt/blenderassetlab/versions/<version>/` and verify integrity before and after
execution. See
[documentation/REMOTE_EXECUTION.md](documentation/REMOTE_EXECUTION.md).

## Protected deployment

Release packages are built deterministically from committed Git objects. The
v1.0.0 baseline remains immutable. Installation uses an owner-supplied manifest
digest as the trust anchor, validated staging, root ownership and atomic
publication; activation and rollback select verified exact versions. Production
deployment is complete on both workers (FluxBox and StoryAI): Blender 4.5.17 LTS
at `/opt/blender/4.5.17/blender`, toolkit at
`/opt/blenderassetlab/versions/1.0.0`, active symlink
`/opt/blenderassetlab/current`, root-only admin at
`/opt/blenderassetlab/admin` (mode 0700), runtime probe at
`/usr/local/lib/blenderassetlab/runtime_probe.py`, protected disposable fixture
at `/opt/blenderassetlab/probe-fixture`, writable jobs at
`/var/lib/blenderassetlab/jobs` and writable cache at
`/var/lib/blenderassetlab/cache`. The dedicated `bal` runtime identity (UID 997,
GID 998 `baljobs`) has no sudo privileges and no deployment credentials. The
production runtime permission probe passed 13/13 on both workers, and the
installed acceptance procedures passed 1,051/1,051 suite and 7/7 acceptance on
both workers, executed as `bal`. Review the security model and owner-operated
commands in
[documentation/DEPLOYMENT.md](documentation/DEPLOYMENT.md).

## Remote worker service (BAL-003, unreleased)

The Python 3.10-compatible worker provides a bearer-authenticated `/api/v1`
HTTP API, durable SQLite queue, configurable concurrency, exact toolkit pinning,
timeouts/cancellation/restart recovery, logs and checksummed artifacts. It
supports the installed reference suite, hardware acceptance and submitted
Blender Python asset jobs. Production jobs are fail-closed unless the Bubblewrap
namespace boundary and delegated cgroup-v2 controls are functional. All
job-writable paths share a size-capped tmpfs; there is no unrestricted command
endpoint or unsafe fallback.

```bash
python3 scripts/bal_worker.py --config config/worker.json --check-config
python3 scripts/bal_worker.py --config config/worker.json
```

Do not use the example token path without creating a private mode-0600 token.
The built-in listener has no TLS and defaults to loopback; use an SSH tunnel or
a reviewed TLS reverse proxy. The BAL-003 prod4 correction passes 106 local
regressions; fresh protected v1.0.0 runs pass 1,051/1,051 reference assertions
and 7/7 hardware checks on both workers. The immutable `bal003-prod4` snapshot
is verified, but deployment and complete installed-service acceptance still require
the owner commands below. The protected v1.0.0 toolkit was not changed.

- [Worker API and execution contract](documentation/WORKER_API.md)
- [OpenAPI 3.1 schema](documentation/worker-api-v1.openapi.json)
- [Security model and verified limitations](documentation/WORKER_SECURITY.md)
- [BAL-003 prod2 root-cause evidence](documentation/BAL003_PROD2_ROOT_CAUSE.md)
- [BAL-003 prod3 root-cause evidence](documentation/BAL003_PROD3_ROOT_CAUSE.md)
- [BAL-003 prod4 root-cause evidence](documentation/BAL003_PROD4_ROOT_CAUSE.md)
- [Owner deployment, operations and rollback](documentation/WORKER_DEPLOYMENT.md)

## Documentation

- [Setup](documentation/SETUP.md)
- [Testing](documentation/TESTING.md)
- [Remote execution](documentation/REMOTE_EXECUTION.md)
- [Release procedure](documentation/RELEASE.md)
- [Deployment and rollback](documentation/DEPLOYMENT.md)
- [Limitations](documentation/LIMITATIONS.md)
- [Legacy scripts](documentation/LEGACY_TESTS.md)

## License

No license has been selected. Do not redistribute or select a license without
owner approval.
