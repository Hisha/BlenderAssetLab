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
- Production protection requires an owner-run root installation under
  `/opt/blenderassetlab`. Unprivileged fixture prefixes are not protected
  deployments, and the fixture owner can write to them.
- A dedicated `bal` runtime identity (UID 997, GID 998 `baljobs`) was created by
  the owner on both workers. It has no sudo or deployment credentials by design;
  read-only release permissions do not sandbox arbitrary Python or other host
  resources.
- Full worker isolation, a job service and remote scheduling are BAL-003, not
  part of this release.
- Installed jobs launched by the laptop runner use the configured SSH user. The
  `bal`-identity probe and suite commands are owner-run; do not claim
  runtime-identity evidence from the SSH-user runs.
- Production acceptance is claimed for both workers based on owner-run evidence:
  runtime permission probe 13/13, installed suite 1,051/1,051, acceptance 7/7,
  release integrity PASS before and after. Filesystem permissions provide
  deployment protection, not complete execution isolation; full worker isolation
  remains BAL-003.
- Production evidence is retained locally under `output/evidence/BAL-002/`.
  All ten JSON reports passed SHA-256 verification. These generated reports
  are excluded from Git and must be retained separately.
- No license has been selected. Distribution terms require owner approval.
- Historical diagnostics such as `tests/station_stress.py` are resource-heavy
  and were not executed for BAL-001.
