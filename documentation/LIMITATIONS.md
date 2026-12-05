# Limitations

- The tagged v1.0.0 release remains a portable toolkit/test foundation and does
  not contain the unreleased BAL-003 worker service. BAL-003 service code is
  installed separately from immutable toolkit releases.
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
- BAL-003 implements fail-closed Bubblewrap plus delegated cgroup-v2 memory/pids
  controls and a size-capped tmpfs spanning all job-writable paths. These are
  production-verified through `bal003-prod3` on FluxBox except for the final
  aggregate PID event: prod3 set the UID-wide RLIMIT to the submitted job value
  and preempted `pids.max`. Prod4 corrects that service policy and the unrelated
  hardware-report interpretation. Its local, protected-toolkit and Ubuntu
  22.04/Bubblewrap component regressions pass, but owner deployment and a
  31/31 installed-service acceptance remain mandatory before BAL-003 completion
  is claimed.
- The capped tmpfs is the hard in-flight aggregate storage boundary. Persistent
  artifacts consume host storage only after bounded validation/streaming and
  still require retention cleanup and host capacity monitoring.
- Installed jobs launched by the laptop runner use the configured SSH user. The
  `bal`-identity probe and suite commands are owner-run; do not claim
  runtime-identity evidence from the SSH-user runs.
- BAL-002 toolkit deployment acceptance is claimed for both workers based on owner-run evidence:
  runtime permission probe 13/13, installed suite 1,051/1,051, acceptance 7/7,
  release integrity PASS before and after. Filesystem permissions provide
  deployment protection, not complete execution isolation. See
  `WORKER_SECURITY.md` for the distinct BAL-003 boundary and remaining evidence.
- Production evidence is retained locally under `output/evidence/BAL-002/`.
  All ten JSON reports passed SHA-256 verification. These generated reports
  are excluded from Git and must be retained separately.
- No license has been selected. Distribution terms require owner approval.
- Historical diagnostics such as `tests/station_stress.py` are resource-heavy
  and were not executed for BAL-001.
