# Setup

## Checkout

Use an ordinary checkout or worktree. Source resolves paths relative to the
checkout; no `~/SpaceAssetLab` directory is required.

```bash
cd BlenderAssetLab
python3 --version
/path/to/blender-4.5.17 --version
```

The first Blender output line must report `Blender 4.5.17 LTS`.

## Blender selection

Choose one of:

```bash
python3 tests/run_reference_suite.py --blender /opt/blender-4.5.17/blender
BLENDER=/opt/blender-4.5.17/blender python3 tests/run_reference_suite.py
python3 tests/run_reference_suite.py            # uses blender from PATH
```

Single tests are invoked directly through Blender:

```bash
/path/to/blender --background --factory-startup --python-exit-code 1 \
  --python tests/references/test_validation.py
```

## Output directories

Default output is `<repository>/output`. Override it for a separate run:

```bash
python3 tests/run_reference_suite.py --output-dir /tmp/bal-run
BAL_OUTPUT_DIR=/tmp/bal-run /path/to/blender --background --python tests/blender_acceptance.py
```

`output/`, report files, renders, logs and generated assets are ignored by Git.
Tracked test source and fixtures remain visible.

## Remote workers

Copy the example configuration and adjust only the local, ignored copy:

```bash
cp config/workers.example.json config/workers.json
python3 scripts/remote_test_runner.py --list-workers
```

`config/workers.json` is ignored because it may contain local host details. SSH
must already work noninteractively; the runner uses `BatchMode=yes` and does not
prompt for passwords or create services.
