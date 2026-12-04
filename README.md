# BlenderAssetLab

BlenderAssetLab v1.0.0 is the portable successor to the SAL-001 reference
toolkit. It contains 15 verified Blender 4.5.17 LTS reference modules, their
independent headless tests, an integration scene, and a laptop-side remote test
runner. This release is a repository and portability foundation; it does not add
modeling features or a worker service.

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
scripts/remote_test_runner.py
config/workers.example.json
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
isolated remote workspace, captures logs, retrieves reports, and writes
`run_manifest.json` with the snapshot digest, actual Blender version and exit
code. See [documentation/REMOTE_EXECUTION.md](documentation/REMOTE_EXECUTION.md).

## Documentation

- [Setup](documentation/SETUP.md)
- [Testing](documentation/TESTING.md)
- [Remote execution](documentation/REMOTE_EXECUTION.md)
- [Release procedure](documentation/RELEASE.md)
- [Limitations](documentation/LIMITATIONS.md)
- [Legacy scripts](documentation/LEGACY_TESTS.md)

## License

No license has been selected. Do not redistribute or select a license without
owner approval.
