# Legacy Scripts and Outputs

These scripts are preserved for historical reference. They are not part of the
reference suite, are not BAL-001 acceptance evidence, and are not auto-run by any
command documented in this repository.

| Script | Status | Reason |
| --- | --- | --- |
| `tests/blender_acceptance.py` | **Current** | Hardware acceptance using the MANIFOLD Boolean solver. |
| `tests/blender_acceptance-v1.py` | Legacy | Older acceptance, EXACT Boolean solver, weaker validation. |
| `tests/blender_acceptance-v2.py` | Legacy | Same as current except it uses the prohibited EXACT solver. |
| `tests/station_stress.py` | Legacy diagnostic | Very heavy 5M-face/4K stress test; not required for BAL-001. |
| `tests/boolean_diagnostic.py` | Legacy diagnostic | Boolean investigation script; not an acceptance test. |

Their output paths were migrated to repository-relative locations under
`output/legacy/` so running one cannot write into an original SpaceAssetLab
installation. Their historical test semantics are otherwise preserved. The
EXACT solver scripts must not be used to justify current geometry correctness.
