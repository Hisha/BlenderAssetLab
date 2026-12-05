# Setup

## Checkout

Use an ordinary checkout or worktree. Source resolves paths relative to the
checkout; no `~/SpaceAssetLab` directory is required.

```bash
cd BlenderAssetLab
python3 --version
/path/to/blender-4.5.17 --version
```

The first Blender output line must report `Blender 4.5.17 LTS`. The suite and
acceptance wrappers enforce this exact version; a different version fails before
tests run.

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

## Protected worker deployment

Packaging and verification are unprivileged. Installing, activating and rolling
back `/opt/blenderassetlab` require the owner to run reviewed commands with root
privileges; the tools never invoke `sudo`. The runtime user has no deployment
credentials or sudo rights. Production deployment is complete on both workers
(FluxBox and StoryAI): Blender 4.5.17 LTS at `/opt/blender/4.5.17/blender`,
toolkit at `/opt/blenderassetlab/versions/1.0.0`, active symlink
`/opt/blenderassetlab/current`, root-only admin at
`/opt/blenderassetlab/admin` (mode 0700), runtime probe at
`/usr/local/lib/blenderassetlab/runtime_probe.py`, protected disposable fixture
at `/opt/blenderassetlab/probe-fixture`, writable jobs at
`/var/lib/blenderassetlab/jobs` and writable cache at
`/var/lib/blenderassetlab/cache`. The dedicated `bal` runtime identity (UID 997,
GID 998 `baljobs`) has no sudo privileges and no deployment credentials. See
[DEPLOYMENT.md](DEPLOYMENT.md) for package hashes, exact owner commands for
FluxBox and StoryAI, runtime-identity setup, rollback and installed-job
verification.
