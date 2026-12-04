# Remote Execution

The remote runner executes tests on an explicit SSH worker from a staged source
snapshot. It does not use, copy from or modify an existing SpaceAssetLab
installation.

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

`--job suite` runs the complete 1,051-check reference suite. `--job acceptance`
runs `tests/blender_acceptance.py`. `--skip-integration` is available for a
faster suite diagnosis.

## Isolation and transfer

For each invocation the runner:

1. builds a local staging directory containing only `VERSION`, `assetlab/`,
   `references/` and `tests/`, excluding caches, reports and generated output;
2. computes a deterministic SHA-256 digest over relative paths and file bytes;
3. creates a unique remote directory under `remote_root/<run-id>/source` and
   `remote_root/<run-id>/output`;
4. transfers the staged snapshot with `rsync`;
5. runs one job from the staged source with `BAL_OUTPUT_DIR` pointed at the
   isolated remote output directory;
6. captures the run log locally and retrieves the remote output directory;
7. writes `run_manifest.json`.

Remote workspaces are retained for inspection. The runner never deletes a
shared root or another run's directory. Neither SSH nor the runner starts a
network service.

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
logs/blender_version.log
logs/run.log
logs/rsync_retrieve.log
output/...
```

`run_manifest.json` records the worker, run ID, source snapshot digest and file
count, requested/resolved Blender, actual Blender version, remote workspace,
timeouts, exit status, timings, log paths and retrieved report path.
