# Testing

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

## Runner unit tests

```bash
timeout --kill-after=5s 60s python3 -m unittest discover \
  -s tests -p 'test_remote_runner.py' -v
```

These tests cover version loading, configuration validation, source snapshot
allowlisting and determinism, path traversal rejection and process timeouts.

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

## What is not verified

The suite verifies Blender geometry, files and renders programmatically. It does
not verify artistic quality or an Unreal Engine import. Unreal unit conversion
is documented only.
