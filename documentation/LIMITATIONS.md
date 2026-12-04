# Limitations

- This release is a portable toolkit and test foundation. It does not provide a
  worker daemon, scheduler, remote API or asset-generation features.
- The required runtime is Blender 4.5.17 LTS. Newer Blender versions are not
  part of the verified baseline; the BAL-001 laptop had Blender 5.2.1, so suite
  execution evidence was collected on the two 4.5.17 workers.
- Rendering is CPU Cycles only. There is no GPU rendering support.
- Boolean operations use the MANIFOLD solver only. Historical scripts that use
  EXACT are preserved but are not run as acceptance evidence.
- The suite verifies geometry, exports and renders programmatically. It does
  not judge artistic quality.
- FBX/GLB files are reimported and compared inside Blender. Unreal Engine
  compatibility is documented (1 m = 100 cm) but not independently verified in
  Unreal Engine.
- Remote execution requires pre-existing noninteractive SSH access and `rsync`.
  The runner does not manage credentials, install software or alter services.
- Remote workspaces are intentionally retained; cleanup is manual and must be
  limited to the specific run directory. No automatic broad cleanup is
  performed.
- No license has been selected. Distribution terms require owner approval.
- Historical diagnostics such as `tests/station_stress.py` are resource-heavy
  and were not executed for BAL-001.
