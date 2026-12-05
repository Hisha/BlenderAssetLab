# Remote Execution

The remote runner executes tests on an explicit SSH worker from either a staged
source snapshot or an exactly versioned installed release. It does not use, copy
from or modify an existing SpaceAssetLab installation.

## Configuration

`config/workers.example.json` documents the schema. Copy it to the ignored
`config/workers.json` and set the host, user and Blender executable for your
workers.

```json
{
  "defaults": {
    "port": 22,
    "connect_timeout": 15,
    "transfer_timeout": 600,
    "remote_root": "~/.cache/blenderassetlab/runs"
  },
  "workers": {
    "worker-name": {
      "host": "host-or-ip",
      "user": "ssh-user",
      "blender": "$HOME/.local/bin/blender"
    }
  }
}
```

`$HOME` and `~` are expanded on the remote host. A local configuration is not
committed. Overrides are available with `--host`, `--user`, `--port`,
`--blender`, `--remote-root` and `--connect-timeout`.

## Selecting a worker and job

`--worker` is required; there is no implicit default worker.

```bash
python3 scripts/remote_test_runner.py --list-workers
python3 scripts/remote_test_runner.py --worker fluxbox --job suite
python3 scripts/remote_test_runner.py --worker storyai --job suite
python3 scripts/remote_test_runner.py --worker fluxbox --job acceptance
```

`--job suite` runs the complete 1,051-check reference suite from a staged
snapshot. `--job acceptance` runs `tests/blender_acceptance.py` from that
snapshot. `--skip-integration` is available for a faster suite diagnosis.

After owner deployment (complete on both workers), run the protected installed
release instead:

```bash
python3 scripts/remote_test_runner.py \
  --worker fluxbox --job suite-installed \
  --release-version 1.0.0 \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json

python3 scripts/remote_test_runner.py \
  --worker storyai --job acceptance-installed \
  --release-version 1.0.0 \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json
```

Installed jobs require an exact version and a trusted local manifest.
`--release-version current` is rejected. The default release root is
`/opt/blenderassetlab`; `--release-root` is for an isolated fixture prefix
created with `baladmin.py --allow-unprivileged-fixture`, never for production.
The installed job runs `versions/<version>/tests/...` directly, so a mutable
`current` link cannot change which code is tested. The runner verifies the remote
tree before and after execution against the local manifest digest, content
digest, commit, archive digest and file count.

## Isolation and transfer

For each invocation the runner:

1. builds a local staging directory containing only `VERSION`, `assetlab/`,
   `references/` and `tests/`, excluding caches, reports and generated output;
2. rejects symlinks, special files and path escapes while copying, then computes
   a deterministic SHA-256 digest over relative POSIX paths and file bytes;
3. creates a unique remote directory under `remote_root/<run-id>/source` and
   `remote_root/<run-id>/output`;
4. transfers the staged snapshot with `rsync` using the same configured SSH
   options (`BatchMode`, connect timeout, port) as every SSH call;
5. recomputes the digest on the worker and aborts before execution if the file
   list, count or digest differs from the local snapshot;
6. runs one job from the source (or from the exact installed release path for
   installed jobs) with `BAL_OUTPUT_DIR` pointed at the isolated remote output;
7. captures the run log locally and retrieves the remote output directory;
8. writes `run_manifest.json`.

Remote workspaces are retained for inspection. The runner never deletes a
shared root or another run's directory. Neither SSH nor the runner starts a
network service.

Jobs export `PYTHONDONTWRITEBYTECODE=1` and set `PYTHONPYCACHEPREFIX` inside the
job output directory. Blender may still attempt bytecode writes, so the redirect
keeps `__pycache__` out of the installed toolkit; the release verifier rejects
any cache or unexpected file if one appears. Tests must run from the installed
release, not a writable staging copy.

For installed jobs the runner first executes a trusted verifier on the worker,
then compares the result with the local manifest before the job, and verifies the
release again afterwards. Any content or manifest change, failed verification or
nonzero job exit marks the run `FAIL`/`ERROR`; a failed verification does not
silently pass.

## Timeouts and exit codes

SSH uses `BatchMode=yes` and a configurable connect timeout. Every rsync and SSH
invocation has a local timeout. The remote job is additionally wrapped in
`timeout --kill-after=10s <seconds>s`. Default job limits are 3,600 seconds for
the suite, 1,800 for acceptance and 600 for command jobs; use `--timeout` to
override.

The remote exit code is propagated as the runner's exit code. A local timeout
returns 124. Configuration errors return 2. A failed probe or transfer writes an
`ERROR` manifest and returns a nonzero status.

## Failure-propagation fixture

The tracked fixture `tests/remote_job_probe.py` writes a marker in the isolated
output directory and exits with a requested status:

```bash
python3 scripts/remote_test_runner.py --worker fluxbox --job command \
  --command "python3 tests/remote_job_probe.py --label failure --exit-code 7"
echo $?   # 7
```

Two invocations have distinct run IDs, remote workspaces and local output
directories. This is used to verify failure propagation and result collection
without weakening a real test.

## Local results

Each run writes locally under `output/remote/<run-id>/`:

```text
run_manifest.json
logs/remote_home.log
logs/remote_mkdir.log
logs/rsync_stage.log
logs/stage_digest.log
logs/release_verify_before.log     # installed jobs
logs/blender_version.log
logs/run.log
logs/release_verify_after.log      # installed jobs
logs/rsync_retrieve.log
output/...
```

`run_manifest.json` records the worker, run ID, source snapshot digest and file
count, requested/resolved Blender, actual Blender version, remote workspace,
timeouts, exit status, timings, log paths and retrieved report path. Installed
jobs additionally record the release version, commit, manifest SHA-256, content
digest, archive SHA-256, file count, integrity-before and integrity-after
reports, and any integrity error.
