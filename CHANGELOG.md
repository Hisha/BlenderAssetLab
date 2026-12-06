# Changelog

## Unreleased

## 1.2.0 — 2026-12-05

- Split saved-state acceptance from generated-pose validation in
  `assembly_validation`: `validate_saved_assembly()` is read-only and measures
  the incoming scene before any pose/correction; `validate_pose_transition()`
  explicitly applies a pose and restores incoming transforms. The compatible
  `validate_assembly(manifest, pose)` path now reports both stages and cannot
  pass a corrupted saved blend merely because a pose repairs it.
- Added save/reopen regression fixtures for displaced articulated links,
  detached barrels, displaced and rotated rods, incorrect joint positions, and
  passing metadata paired with incorrect geometry. All six corrupted saved
  states fail acceptance even though the declared default pose repairs their
  transforms; successful and unsuccessful transition restoration is tested.
- Added tagged scene inventories for components, joints, mates and actuators;
  omissions of entire tagged records now fail manifest/scene reconciliation.
  The expanded modeling suite passes 23/23 test scripts and 2,466 total
  assertions on both Blender 4.5.17 workers; the BAL-008A acceptance module
  passed 46/46 assertions on each worker.
- Evidence and cross-suite run details are under `output/BAL-008A/`.

- Diagnosed the preserved BAL-007 experiment in a read-only Blender process.
  Confirmed consumer misuse (direct parenting displaced the upper assembly and
  hydraulic mounts by up to 1.675 m), a v1.1.0 toolkit defect in
  `multi_segment_boom` (stale `matrix_world` collapsed all boom joints to the
  base), and missing assembly/persistence/validation capability. Evidence and
  classification are in `output/BAL-008/diagnosis.md`.
- Added `assetlab.modeling.mechanical_assembly`, a general-purpose facade for
  named components and local attachment frames, world-preserving mating,
  fixed/revolute joints, multi-link chains, named poses, dynamic actuators with
  fixed barrel/rod lengths and positive engagement, and a portable JSON
  manifest stored in a blend text datablock. No excavator-specific generator
  was added.
- Added `assetlab.modeling.assembly_validation`, an independent validator that
  resolves evaluated transforms and geometry without importing the builder.
  It reports measured values, tolerances, part identifiers and failure reasons,
  and validates default/alternate poses, motion, parent hierarchy, joints,
  mates, hydraulic mounts (<= 0.02 m), axes (<= 1 degree), lengths, engagement,
  stroke bounds and closed-solid geometry.
- Corrected `multi_segment_boom` to update the dependency graph before reading
  joint world transforms, and `_core.Assembly.set_parent` to update and snapshot
  world transforms before reparenting. Existing signatures and behavior are
  preserved.
- Added `test_mechanical_assembly.py` (161 assertions) and
  `test_assembly_validation.py` (46 assertions, including every mandatory
  negative fixture). The expanded modeling suite passes 22/22 tests and
  2,420/2,420 assertions on FluxBox and StoryAI, up from the 2,213 BAL-006
  baseline; the original reference suite remains 1,051/1,051 checks per worker,
  local Python regressions remain 107/107, and hardware acceptance remains 7/7.
- Added two general-purpose demonstrations: an articulated industrial transfer
  linkage with two hydraulic actuators and a deployable sensor mast on a
  rotated/tilted support. Each has an editable blend, default/alternate pose
  evidence, independent reopened validation, a validated 640x480 CPU Cycles
  studio preview, and FBX/GLB exports independently reimported with matching
  dimensions, bounds, triangle/volume and material checks under
  `output/BAL-008/demos/`.

## 1.1.0 — 2026-12-05

- Began BAL-006 with reusable tires/treads, road wheels, idlers, rollers,
  paired visual sprockets, closed pitch-sampled track loops and suspension
  mounts. Group 1 passes 341/341 real Blender assertions on FluxBox and StoryAI.
- Added limited pivots, collared boom segments, hierarchical multi-segment
  booms, pin linkages and hydraulically equipped articulated arms. BAL-006
  Group 2 passes 115/115 assertions on both Blender workers.
- Added validated oriented section lofts, tapered/curved bodies, explicit open
  hulls and closed radial-thickness shells. BAL-006 Group 3 passes 36/36
  assertions on both Blender workers.
- Added bend-validated cables/conduits, bundles, connectors and clamps. BAL-006
  Group 4 passes 63/63 assertions on both Blender workers.
- Re-rendered both saved BAL-005 demonstration blends to separate 1280x960,
  64-sample CPU Cycles previews with unchanged mesh geometry/transforms and
  programmatically validated PNG output.
- Added explicit attachment frames, deterministic mating transforms, sockets,
  fastened plates and validated paired flanges. BAL-006 Group 5 passes 63/63
  assertions on both Blender workers.
- Added modular walls/openings, slabs, columns, measured stairs, supported
  platforms and railings. BAL-006 Group 6 passes 92/92 assertions on both
  Blender workers.
- Added hollow crates, ribbed cargo containers, flat/rounded visual tanks,
  hoops, saddles and open-bore access fittings. BAL-006 Group 7 passes 125/125
  assertions on both Blender workers.
- Added reusable tool mounts, configurable-tooth buckets, posed grippers,
  radial claws and segmented augers. BAL-006 Group 8 passes 211/211 assertions
  on both Blender workers.
- Completed BAL-006 aggregate verification: 20/20 modeling modules and 2,213
  assertions on each Blender worker, a 148-object tracked articulated demo with
  verified GLB reimport, untouched 1,051-assertion reference suites on both
  workers, and 107 local tests plus 22 subtests.
- Corrected BAL-005 documentation: public APIs include useful annotations but
  were not comprehensively type annotated or verified as such.

- Began BAL-005 in the separate `assetlab.modeling` package. Added verified
  structural beams, hollow/profile members, gussets, brackets, configurable
  frames, cross bracing, trusses and platforms with arbitrary endpoint support.
  The focused Group 1 Blender test passes 101/101 assertions on FluxBox and
  StoryAI using Blender 4.5.17 LTS.
- Added BAL-005 armor panels with nonrectangular outlines, applied bevels,
  layers, validated MANIFOLD cutouts/recesses, segments and mounting features.
  Group 2 passes 61/61 assertions on each Blender worker.
- Added visual mechanical components: shafts, collars, bushings, bearing
  housings, pin joints, hinges, flanges, couplings, spur gears and sprockets.
  Group 3 passes 79/79 assertions on each Blender worker.
- Added geometric surface detailing for fasteners, vents, louvers, grilles,
  seams, ribs and recessed access plates. Group 4 passes 118/118 assertions on
  each Blender worker.
- Added stable surface frames, point/segment placement, linear/grid/radial
  patterns and explicit raycast miss handling. Group 5 passes 45/45 assertions
  on each Blender worker.
- Added articulated hydraulic cylinders with measured extension/engagement,
  clevises, caps, rods, hoses and fittings. Group 6 passes 116/116 assertions on
  each Blender worker.
- Added industrial Principled presets for paint, metals, rubber, glass and
  emissive indicators, including procedural export warnings. Group 7 passes
  46/46 assertions on each Blender worker.
- Added radiator, heat exchanger, fan, duct and vent assemblies. Group 8 passes
  150/150 assertions on each Blender worker.
- Added equipment mounts, motors, generators and coupled power units. Group 9
  passes 200/200 assertions on each Blender worker.
- Added hinged doors/hatches, ladders, handrails, walkways and removable access
  panels. Group 10 passes 190/190 assertions on each Blender worker.
- Added safe asset finishing with evaluated validation, measured cleanup,
  material/bounds handling and retained failure evidence. Group 11 passes 32/32
  assertions on each Blender worker.
- Added deterministic collection/preview/export pipeline with editable blend,
  FBX, GLB, validated PNG, JSON metadata and GLB reimport verification. Group 12
  passes 29/29 assertions on each Blender worker.
- Completed BAL-005 aggregate verification: 12/12 modeling tests and 1,167
  assertions on both Blender workers, two combined multi-system asset demos,
  107/107 local regressions, the protected 1,051-assertion reference suite and
  all seven hardware acceptance checks on both workers.

- Completed BAL-003 production deployment on FluxBox and StoryAI using
  bal003-prod4. Both workers passed all 31 mandatory production checks,
  with zero failures, zero blocked checks and exit status 0.
- Final acceptance-client corrections and local process-control fixture
  adjustments bring the complete local regression suite to 107/107 PASS.
- Both production services are active, enabled at boot and bound exclusively
  to loopback. Final production evidence is collected and checksum-verified.
- Protected toolkit v1.0.0 remains unchanged. BAL-004 client integration
  is the next assignment.

- Implemented the BAL-003 persistent remote Blender worker: authenticated
  versioned HTTP API, SQLite queue/state machine, configurable concurrency,
  cancellation/timeouts/restart recovery, exact release verification, safe
  inputs/logs/checksummed artifacts, explicit retention cleanup and structured
  errors.
- Added a fail-closed Bubblewrap backend for submitted Blender Python with
  mount/PID/user/network namespaces, dropped capabilities and CPU/memory/process/
  file/wall limits. Missing namespace support disables submitted scripts rather
  than falling back to unsandboxed execution.
- Added example configuration, hardened systemd unit, OpenAPI schema, deployment/
  security/API documentation, a minimal smoke client and deterministic Blender
  demo with independent artifact validation.
- Added 24 BAL-003 automated tests; the combined local suite passes 79 tests and
  retains all 55 BAL-002 regressions. Unprivileged API/Blender smoke tests passed
  on FluxBox and StoryAI; production service/sandbox deployment remains pending
  owner approval because Bubblewrap is not installed on the workers.
- Production-readiness hardening adds a size-capped tmpfs for all job-writable
  storage, delegated per-job cgroup-v2 memory/pids enforcement, cgroup-wide
  termination, race-resistant artifact downloads, hardlink rejection and
  stricter fail-closed capability reporting.
- Added a machine-readable production acceptance client and deterministic
  allowlisted service-code snapshot/inventory tooling. Final local regressions
  pass 91/91; fresh reference suites pass 1,051/1,051 on both workers.
- Corrected the first BAL-003 production deployment for Ubuntu 22.04
  Bubblewrap 0.6.1 by replacing its unsupported `--size` argument with an outer
  private size-bounded tmpfs, retaining all systemd namespace restrictions and
  fail-closed behavior.
- Corrected cgroup-v2 delegation initialization for the no-internal-process
  rule, added real controller/limit readiness probes and sanitized diagnostics,
  and retained aggregate memory/PID enforcement plus cgroup-wide cleanup.
- Corrected production acceptance API envelopes and failure handling: readiness
  gates dependent jobs, mandatory BLOCKED tests fail overall, enforcement tests
  require execution evidence, and handled failures still write JSON reports.
  The expanded local suite passes 96/96; protected toolkit regressions pass
  1,051/1,051 and 7/7 on both workers. `bal003-prod2` is built but not deployed.
- Prepared `bal003-prod3`: fix trusted Bubblewrap command construction, retain
  metadata on artifact collection failure, accept legitimate empty files while
  specifically rejecting unsafe nodes, capture cgroup memory/PID/cleanup
  counters, and require exact enforcement/report evidence in production
  acceptance. The permanent unit uses `ProcSubset=all`; 101/101 local tests and
  fresh 1,051/1,051 plus 7/7 runs pass on both workers. Production acceptance
  remains owner-executed and is not claimed.
- Prepared `bal003-prod4` for the final two prod3 failures. Hardware acceptance
  now validates its real seven-test schema without requiring the reference
  suite's top-level status. Per-job cgroup `pids.max` is authoritative while
  UID-wide `RLIMIT_NPROC` uses the fixed administrator service ceiling; the
  process probe records errno/task/cleanup evidence and acceptance requires a
  positive cgroup max event. Local regressions pass 106/106 and protected
  1,051-assertion plus 7/7 runs pass on both workers.

- Added deterministic release packages built from committed Git objects with a
  strict allowlist, SHA-256 inventory, content digest and sidecar manifest.
- Added archive verification that rejects tampering, missing/extra files,
  absolute paths, traversal, duplicate paths, symlinks, hardlinks and special
  entries, with an owner-supplied manifest digest as the trust anchor.
- Added owner-reviewable install, activate, list, exact-version pin, verify and
  rollback tools for `/opt/blenderassetlab`, using validated staging, atomic
  publication, root ownership and duplicate-version rejection.
- Added fixture-mode deployment tests and a non-destructive runtime protection
  probe for a dedicated unprivileged runtime identity.
- Hardened the remote runner: SSH options shared by rsync/SSH, post-transfer tree
  digest verification, symlink and special-file rejection, strict Blender 4.5.17
  enforcement, installed-job modes, before/after release integrity verification,
  release metadata in manifests, and bytecode caches redirected to job output.
- Added deployment, rollback and security documentation. `v1.0.0` remains
  unchanged; this work is unreleased until owner approval.
- Production deployment completed on both workers (FluxBox and StoryAI):
  Blender 4.5.17 LTS at `/opt/blender/4.5.17/blender`, toolkit at
  `/opt/blenderassetlab/versions/1.0.0`, active symlink
  `/opt/blenderassetlab/current`, root-only admin at
  `/opt/blenderassetlab/admin` (mode 0700), runtime probe at
  `/usr/local/lib/blenderassetlab/runtime_probe.py`, protected disposable fixture
  at `/opt/blenderassetlab/probe-fixture`, writable jobs at
  `/var/lib/blenderassetlab/jobs` and writable cache at
  `/var/lib/blenderassetlab/cache`.
- Production runtime permission probe passed 13/13 on both workers; installed
  acceptance procedures passed 1,051/1,051 suite and 7/7 acceptance on both
  workers, executed as `bal` (UID 997, GID 998 `baljobs`), with release integrity
  `PASS` before and after.
- Corrected `documentation/DEPLOYMENT.md` to the actual production layout, fixed
  staging instructions to use unique `mktemp` directories with `rsync -R` and
  bytecode-cache exclusion, documented the admin directory root-owned mode 0700
  and privileged-shell working-directory entry, and provided administrator
  commands to collect actual production JSON reports into local
  `output/evidence/` directories.

## 1.0.0 — 2026-12-04

- Migrated the SAL-001 reference toolkit into BlenderAssetLab without changing
  modeling behavior.
- Added `VERSION` as the single authoritative version source, read through
  `assetlab.version`.
- Made toolkit, test and demonstration output repository-relative with
  `BAL_OUTPUT_DIR` / `--output-dir` overrides.
- Removed required developer-home and original SpaceAssetLab paths.
- Added a laptop-side SSH/rsync remote test runner with staged snapshots,
  isolated per-run workspaces, timeouts, exit-code propagation, logs, retrieved
  reports and run manifests.
- Added runner unit tests and a controlled remote failure-probe fixture.
- Added documentation, ignore rules and release guidance.
- Labeled historical acceptance and diagnostic scripts. The current hardware
  acceptance script uses the MANIFOLD Boolean solver; historical versions are
  not acceptance evidence.
- Preserved the 15 reference modules, their public APIs and the 1,051-check
  baseline semantics.
