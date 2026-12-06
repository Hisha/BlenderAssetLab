# BAL-008A Progress

**Status: COMPLETE — saved-state acceptance hardened and all requested
regressions passed**

- Confirmed root cause: `validate_assembly(manifest, named_pose)` applied the
  declared default pose and rewrote actuator-part transforms from saved local
  frames before measuring the scene. Thus disconnected saved objects could be
  silently corrected before checks.
- Added `validate_saved_assembly()` for read-only inspection of the incoming
  saved scene and `validate_pose_transition()` for explicit generated-pose
  validation with transform restoration. `validate_assembly()` remains
  backward-compatible: `pose=None` is read-only; a supplied pose validates the
  incoming saved state first, then the transition, and aggregates both results.
- Read-only validation does not change transforms, hierarchy, mesh geometry or
  manifest data. Successful and failing transitions were checked for scene
  restoration, including a failure after an earlier joint had already moved.
- Added scene inventory tags for component roots, joint markers, mates and
  actuator parts. New-format saved scenes now fail if entire tagged component,
  joint, mate or actuator records are missing from the manifest. Older
  untagged BAL-008 files remain supported; omitted whole records cannot be
  inferred when neither scene nor manifest retains an inventory record.
- Added `tests/modeling/test_saved_assembly_acceptance.py`. It saves and reopens
  six corrupted `.blend` fixtures: displaced articulated child, detached
  barrel, displaced rod, rotated rod, incorrect second-joint position, and
  metadata claiming a correct connection while the barrel is detached.
  - Every actual saved-state report returned FAIL; measured joint-position
    errors were 0.250 m and 0.220 m, mount errors were 0.150 m, 0.140 m and
    0.180 m, and rotated-rod axis error was 12.00001 degrees.
  - Each declared-default transition returned PASS (the pose would repair the
    saved geometry), while legacy aggregate acceptance remained FAIL.
  - Read-only and both successful/unsuccessful transition paths preserved the
    required scene state.
  - Focused module: 46/46 assertions, 0 failures; 5.839527 s FluxBox and
    3.998953 s StoryAI.
- Final full modeling suite: 23/23 scripts, 2,466 total assertions, 0 failures.
  - FluxBox: 67.322704 s suite / 73.220 s runner,
    `20261205T235052Z-f6614e24`.
  - StoryAI: 44.672639 s suite / 48.541 s runner,
    `20261205T235052Z-072493c8`.
- Final reference suite: 16/16, 1,051 assertions, 0 failures:
  FluxBox 49.949 s (`20261205T235207Z-117f5260`); StoryAI 37.583 s
  (`20261205T235207Z-43f1ad1e`).
- Final hardware acceptance: 7/7 checks, 0 failures:
  FluxBox 4.030 s (`20261205T235207Z-65f9f356`); StoryAI 2.969 s
  (`20261205T235207Z-05f56aaa`).
- Final local Python regressions: 107 tests, 0 failures, 7.633 s.
- All final worker runs used staged digest
  `27c8deaa26c430cd2757616cf8fec505c5490e13f5d7fcd4a5c7e377b4422d7d`,
  Blender 4.5.17 LTS, and did not access the protected release installation.
- Evidence, corrupted blends, run manifests and reports are indexed under
  `output/BAL-008A/`. `VERSION` remains `1.1.0`; no commit, tag, push,
  deployment, installation or service change was made.

# BAL-008 Progress

**Status: COMPLETE — diagnosis, assembly API, independent validation, demos and
cross-host regressions verified**

- Started from the uncommitted v1.1.0 development tree (`d4e978d`); `VERSION`
  remains `1.1.0`, BAL-004 was not resumed, and original reference
  modules/tests, protected installations and worker infrastructure were not
  modified.
- Diagnosed the preserved BAL-007 experiment in a separate read-only Blender
  4.5.17 process. Measured upper-assembly/hydraulic displacement of 1.550 m to
  1.675 m from direct parenting without world preservation; reproduced the
  v1.1.0 `multi_segment_boom` defect where all four joints collapsed to
  `(0.8, 0, 2.2)`; identified the absence of a reusable assembly/persistence/
  measured-validation capability. Evidence: `output/BAL-008/diagnosis.md` and
  `output/BAL-008/bal007_diagnosis.json`. No BAL-007 artifact was modified.
- Added `assetlab/modeling/mechanical_assembly.py`: named components with real
  roots and part references, named object-local attachment frames, atomic
  world-preserving mating with cycle rejection, fixed/revolute joints with
  limits, multi-link pose evaluation, dynamic actuators with fixed barrel/rod
  lengths and positive engagement, and a portable manifest stored in the blend.
- Added `assetlab/modeling/assembly_validation.py`, independent of the builder.
  It validates existence/parenting, attachments, mates, joint
  origins/axes/limits, stationary roots, descendant motion, hydraulic mount
  error (<= 0.02 m), axis error (<= 1 degree), fixed lengths, engagement, stroke
  bounds and closed-solid geometry, with measured values and failure reasons.
  It restores the incoming scene after validation by default.
- Corrected `articulated_assemblies.multi_segment_boom` (dependency-graph
  update before reading joint world transforms) and
  `_core.Assembly.set_parent` (update and snapshot world transforms before
  reparenting), preserving existing signatures.
- Added `tests/modeling/bal008_fixture.py`,
  `tests/modeling/test_mechanical_assembly.py` (161 assertions) and
  `tests/modeling/test_assembly_validation.py` (46 assertions). The validator
  test includes all mandatory negative fixtures: displaced child, wrong
  orientation, missing attachment/component/part/rod, invalid parent,
  disconnected actuator endpoint, misaligned rod, insufficient engagement,
  exceeded stroke/angle, and metadata that claims success while geometry is
  displaced.
- Expanded modeling suite: 22/22 tests, 2,420 assertions, 0 failures on each
  worker (BAL-006 baseline: 20 tests, 2,213 assertions).
  - FluxBox: 39.230196 s suite time, 43.980 s runner time, run
    `20261205T231545Z-7f55e309`.
  - StoryAI: 38.965682 s suite time, 42.285 s runner time, run
    `20261205T231545Z-dbbcf653`.
- Original reference suite: 16/16 modules+integration, 1,051 assertions,
  0 failures on each worker.
  - FluxBox: 42.912 s runner time, run `20261205T231449Z-8f0ee85c`.
  - StoryAI: 37.213 s runner time, run `20261205T231449Z-281deedc`.
- Local Python regressions: 107 tests, 0 failures in 7.690 s.
- Hardware acceptance: 7/7 checks, 0 failures on each worker.
  - FluxBox: 3.955 s, run `20261205T231532Z-7517c289`.
  - StoryAI: 2.913 s, run `20261205T231526Z-4ebc3c22`.
- All worker runs used staged development code with digest
  `f6d2f75d86d67493d8e3c0260e598dff8483805917fd6810109c4c9da8e9b94c`.
  They did not use the immutable v1.1.0 installation.
- Built two distinct general-purpose demos with the public assembly API:
  an articulated industrial transfer linkage (two serial joints, fixed tool,
  two actuators) and a deployable sensor mast on a support rotated 28 degrees
  about Z and tilted 8 degrees about Y. Both include editable blends,
  default/alternate pose evidence, independent reopened default/alternate/motion
  validation with state restoration, validated 640x480 CPU Cycles previews, and
  FBX/GLB exports independently reimported with matching object counts,
  dimensions, bounds, triangles, signed volume and materials.
- Updated `documentation/BAL005_MODELING.md` with the assembly quick start,
  conventions, save/reopen contract, validation contract, common parenting
  mistakes and limitations. Added the Unreleased changelog entry and this
  report.
- No commit, push, tag, deployment, release, software installation or sudo was
  performed. Reproducible evidence is indexed in `output/BAL-008/README.md`.

# BAL-006 Progress

**Status: COMPLETE — all 8 groups, previews, demo and final regressions verified**

- Continued directly from the complete uncommitted BAL-005 tree; BAL-004,
  protected installations, original references/tests and `VERSION` remain
  untouched.
- Group 1 `tracks_and_wheels`: added editable toroidal tires with optional
  tread blocks, road wheels, flanged idlers, return rollers, paired visual
  sprockets, closed capsule paths, pitch-adjusted tangent track links and
  suspension mounts. APIs expose explicit world axle axes, attachments and
  closure/actual-pitch metadata; mechanisms are labeled visual-only.
- Focused Blender 4.5.17 test validates every solid, positive signed volume,
  two orientations, link tangent alignment, closure, counts, attachments and
  invalid-input/no-side-effect behavior.
  - FluxBox: 341/341 PASS, 2.828870 s, run
    `20261205T175040Z-6fe73a85`.
  - StoryAI: 341/341 PASS, 1.974032 s, run
    `20261205T175053Z-ef766786`.
- A first FluxBox execution correctly exposed reflected tread-block winding;
  the transform basis was corrected and the complete test rerun. Two earlier
  pre-staging probes were blocked by unsafe local OpenSSH system-config
  ownership; verified runs used an isolated `/tmp` launcher with `-F /dev/null`
  and did not alter OS configuration.
- Group 2 `articulated_assemblies`: added limited/posed pivot joints, end-
  collared boom segments, serial multi-segment booms with preserved hierarchy,
  open/closed pin linkages and articulated arms with optional verified BAL-005
  hydraulic actuators. Relative angles use an explicit world joint axis;
  endpoints and joint attachments are returned in world space.
  - FluxBox: 115/115 PASS, 0.827177 s, run
    `20261205T175332Z-1c35fea7`.
  - StoryAI: 115/115 PASS, 0.535689 s, run
    `20261205T175345Z-11e8a47c`.
  - Both used staged digest
    `d83f8b6e28b3715333086d0735cfa7f725bcdbe8cc3008ea41db6f43e173a15c`.
- Group 3 `hull_geometry`: added simple-polygon validation, rectangular/
  elliptical/rounded sections, oriented equal-topology section lofts, tapered
  bodies, curved polyline bodies, explicit open lofts and closed radial-inset
  wall shells. Topology changes between sections are explicitly unsupported.
  - FluxBox: 36/36 PASS, 0.213436 s, run
    `20261205T175625Z-c3dec04f`.
  - StoryAI: 36/36 PASS, 0.215718 s, run
    `20261205T175635Z-f870d6a3`.
  - Both used staged digest
    `c1677a065c73700ce8920c7c6fcdfd2c0f2547f12b95f8fbf6087e60d2f9791c`.
- Group 4 `cabling_systems`: added route/bend validation, mesh or editable
  cables, routed conduit envelopes, deterministic cable bundles, stepped
  endpoint connectors and annular mounting clamps. Conduit wall thickness is
  explicitly layout intent; a hollow swept wall is not claimed.
  - FluxBox: 63/63 PASS, 0.381119 s, run
    `20261205T180024Z-689e4b62`.
  - StoryAI: 63/63 PASS, 0.368328 s, run
    `20261205T175918Z-bd2804d6`.
- BAL-005 preview correction is complete from the saved blends. Both separate
  1280x960 PNGs used Cycles CPU, 64 samples, 8 threads, denoising, orthographic
  three-quarter framing, neutral gray world, key/fill/rim area lights and
  exposure 0.35. Pre/post mesh geometry+transform SHA-256 digests matched.
  - Industrial Actuator Station: 48 meshes, three original materials, render
    46.474390 s, run `20261205T175918Z-6e4b509e`.
  - Generator Service Walkway: 88 meshes, two original materials, render
    37.150813 s, run `20261205T180024Z-dec2652f`.
  - Exact retrieved paths are under each run's
    `output/bal006/corrected_previews/`; PNG integrity, 1280x960 dimensions,
    alpha and pixel variation passed. Images were not visually inspected.
- Group 5 `modular_connections`: added immutable attachment frames, frame
  transformation, deterministic offset/twist mating, object placement,
  rectangular/circular bolt points, annular sockets, fastened mounting plates
  and paired flanged connections. A discovered MANIFOLD tessellation defect
  (eight sub-micron degenerate edges after sequential bolt-hole cuts) was fixed
  by ≤1 micrometre degenerate cleanup followed by mandatory full closed-solid
  validation.
  - FluxBox: 63/63 PASS, 0.700963 s, run
    `20261205T180334Z-8011a78f`.
  - StoryAI: 63/63 PASS, 0.688193 s, run
    `20261205T180346Z-59730243`.
  - Both used digest
    `a2869035259659a2f8d7cfdb2aeb5119214228e3ab8c9c8d439a95e87632fd85`.
- Group 6 `architectural_components`: added modular wall solids with true
  rectangular voids, top-referenced floor slabs, arbitrary-endpoint rectangular
  or round columns, measured stacked stairs, supported/railed platforms and
  path railings. All are explicitly non-certified visual/layout components.
  - FluxBox: 92/92 PASS, 0.403599 s, run
    `20261205T180625Z-c81819e6`.
  - StoryAI: 92/92 PASS, 0.399662 s, run
    `20261205T180625Z-fd878641`.
  - Both used digest
    `842f25f13d40001babfe1f264c19d8bb7057a28f85c0d9aed8a6ee72743485e6`.
- Group 7 `containers_and_tanks`: added six-panel hollow crates, split-door
  ribbed cargo containers, flat/ellipsoidal-head visual cylindrical tanks,
  reinforcement hoops, mounting saddles and open-bore access fittings. Tanks
  are explicitly not pressure rated; ports explicitly do not cut tank walls.
  - FluxBox: 125/125 PASS, 0.808411 s, run
    `20261205T180939Z-fe5b9317`.
  - StoryAI: 125/125 PASS, 0.818456 s, run
    `20261205T180939Z-14dfed54`.
  - Both used digest
    `84bc548a65104849a466dd309cb1e2ac22eac8ef68e41575a153bb9ace57ec96`.
- Group 8 `tooling_components`: added reusable annular tool mounts, open visual
  excavator buckets with configurable teeth, symmetric posed grippers, radial
  claws and segmented visual augers. All explicitly exclude simulation and
  engineering certification.
  - FluxBox: 211/211 PASS, 1.373669 s, run
    `20261205T181200Z-4b42a0ed`.
  - StoryAI: 211/211 PASS, 0.931025 s, run
    `20261205T181200Z-a8543a35`.
  - Both used digest
    `745ac520235d40a7d10194914b3450d891c370ac02184c43ca45891ca8775c76`.
- Combined tracked articulated utility machine verified on both workers: 148
  source mesh objects, two 50-link loops, zero measured arm/bucket attachment
  error, editable blend, FBX, GLB, validated preview and JSON; GLB reimport
  passed. FluxBox run `20261205T181359Z-b4bcb873` (7.153126 s), StoryAI run
  `20261205T181359Z-5be16400` (4.859507 s).
- Final expanded modeling suite: 20/20 modules, 2,213 assertions, zero failures
  on each worker. This preserves the 12 BAL-005 tests/1,167 assertions and adds
  eight BAL-006 tests/1,046 assertions.
  - FluxBox: 34.103791 s, run `20261205T181438Z-635b1354`.
  - StoryAI: 33.886994 s, run `20261205T181438Z-dff7b3cd`.
- Untouched reference suite: 16/16 tests and 1,051/1,051 assertions PASS on
  both workers. FluxBox run `20261205T181531Z-b74c9c5d`; StoryAI run
  `20261205T181531Z-0dcd24ac`.
- Local laptop-side regression: 107 tests plus 22 subtests PASS in 7.66 s using
  `pytest -q tests/test_*.py`. A raw `pytest -q` invocation was not a valid
  regression command because it attempted to import Blender-only scripts
  without `bpy`; this is not reported as test execution.
- Final audit: Python compilation and `git diff --check` PASS; no `EXACT`
  solver use; no changes to `VERSION`, original references/tests, worker
  implementation or protected installations. No commit, push, tag or deploy.

# BAL-005 Progress

**Status: COMPLETE — all 12 groups and final regressions verified**

- Baseline confirmed at `113db9a`; BAL-004 was not resumed.
- Added the separate `assetlab.modeling` package without changing original
  reference modules, original reference tests, production installations or
  `VERSION`.
- Group 1 `structural_components`: implemented rectangular/round solid beams,
  rectangular/round hollow sections, I/U/L profiles, arbitrary-plane gussets,
  mounting brackets, planar frames with cross bracing, Warren trusses and
  supported platforms. Members accept arbitrary world endpoints/orientations;
  assemblies expose editable parts and named attachment points.
- Focused Blender 4.5.17 test: 101 assertions, zero failures on both workers.
  - FluxBox: PASS, 0.422350 s, run `20261205T164638Z-cd6e3bae`.
  - StoryAI: PASS, 0.413340 s, run `20261205T164721Z-b2a254a9`.
- Evidence: `output/remote-bal005/<run-id>/`; generated output is outside Git.
- Group 2 `armor_panels`: implemented arbitrary polygon plates, applied bevels,
  layered armor, validated MANIFOLD circular/rectangular cutouts, true recessed
  panels with inserts, segmented plating and boss/hole mounting points.
  - FluxBox: 61/61 PASS, 0.351769 s, run `20261205T165138Z-30a0e151`.
  - StoryAI: 61/61 PASS, 0.366070 s, run `20261205T165153Z-24acc9b3`.
- Group 3 `mechanical_components`: implemented shafts, collars, flanged
  bushings, bearing housings, pin joints, hinges, bolt-hole flanges, couplings,
  visual spur gears and visual sprockets. Manufacturing/contact certification
  is explicitly excluded for generated gear and sprocket profiles.
  - FluxBox: 79/79 PASS, 0.900604 s, run `20261205T165554Z-ad77b63a`.
  - StoryAI: 79/79 PASS, 0.583197 s, run `20261205T165608Z-f780a406`.
- Group 4 `surface_detailing`: implemented geometric bolts, nuts, washers,
  rivets, explicit fastener patterns, through-slotted vents, louvers, grilles,
  MANIFOLD recessed seams, raised ribs and recessed access details.
  - FluxBox: 118/118 PASS, 0.606707 s, run `20261205T165937Z-e414183b`.
  - StoryAI: 118/118 PASS, 0.593462 s, run `20261205T170010Z-c28b22b4`.
- Group 5 `surface_placement`: implemented stable +Z-normal local frames,
  explicit point/normal and segment alignment, unlinked/linked duplication,
  linear/grid/radial patterns and typed raycast hit/miss handling.
  - FluxBox: 45/45 PASS, 0.263499 s, run `20261205T170223Z-e36954c4`.
  - StoryAI: 45/45 PASS, 0.260933 s, run `20261205T170239Z-6f8b5ef6`.
- Group 6 `hydraulic_systems`: implemented barrels, engaged piston rods, solid
  and annular end caps, transverse clevis/pin mounts, mount-distance-derived
  extension validation, editable/mesh hoses and endpoint fittings.
  - FluxBox: 116/116 PASS, 0.517047 s, run `20261205T170535Z-ac9edede`.
  - StoryAI: 116/116 PASS, 0.507650 s, run `20261205T170620Z-48538959`.
- Group 7 `industrial_materials`: implemented configurable painted steel, bare
  metal, worn metal, rubber, glass and emissive indicators plus a reusable
  palette and material assignment helper. Procedural export limitations are
  stored on each material and documented in the module.
  - FluxBox: 46/46 PASS, 0.415422 s, run `20261205T170909Z-bcf0de86`.
  - StoryAI: 46/46 PASS, 0.265996 s, run `20261205T170924Z-c2e1ca98`.
- Group 8 `cooling_systems`: implemented framed radiators with fin/tube density,
  arbitrary-axis fan housings/hubs/blades, multi-row heat exchangers, arbitrary-
  endpoint rectangular hollow ducts and combined slotted vent/duct assemblies.
  - FluxBox: 150/150 PASS, 1.169129 s, run `20261205T171155Z-b76e2888`.
  - StoryAI: 150/150 PASS, 0.794473 s, run `20261205T171245Z-c8c13dc0`.
- Group 9 `power_systems`: implemented rail/pad equipment mounts, arbitrary-axis
  finned motors, generators with cooling fans, and mounted motor/generator power
  units with couplings and named shaft/electrical/cooling attachment points.
  - FluxBox: 200/200 PASS, 1.401490 s, run `20261205T171447Z-55a0132c`.
  - StoryAI: 200/200 PASS, 0.942026 s, run `20261205T171501Z-ce47517e`.
- Group 10 `access_systems`: implemented kinematic framed doors/hatches,
  arbitrary-endpoint ladders, path handrails, supported one/two-sided walkways
  and removable polygon access panels with bosses or real through-holes.
  - FluxBox: 190/190 PASS, 1.274666 s, run `20261205T171707Z-bd66270e`.
  - StoryAI: 190/190 PASS, 0.858196 s, run `20261205T171730Z-a2c506f9`.
- Group 11 `asset_finishing`: implemented signed normal reports, disposable
  evaluated-mesh validation, duplicate-by-default measured cleanup, explicit
  in-place opt-in, material assignment/replacement, combined bounds and
  collection finishing that raises with retained evidence on invalid results.
  - FluxBox: 32/32 PASS, 0.423633 s, run `20261205T172130Z-59cccfcf`.
  - StoryAI: 32/32 PASS, 0.272157 s, run `20261205T172150Z-92b316a3`.
- Group 12 `asset_pipeline`: implemented deterministic naming, collection
  organization, studio preview setup, strict pre-export validation, editable
  blend plus FBX/GLB output, programmatic PNG validation, GLB reimport geometry/
  material comparison and JSON metadata with explicit units/Unreal disclaimer.
  - FluxBox: 29/29 PASS, 0.806693 s, run `20261205T172451Z-0f628578`.
  - StoryAI: 29/29 PASS, 0.526376 s, run `20261205T172505Z-9f9db715`.
- Final aggregate modeling suite: 12/12 tests, 1,167 assertions, zero failures
  on each worker. FluxBox completed in 29.458362 s (run
  `20261205T173010Z-92ad8972`); StoryAI completed in 19.396267 s (run
  `20261205T173051Z-6d270441`).
- Two combined demonstrations produced independently validated `.blend`, FBX,
  GLB, PNG and JSON artifacts on each worker: a 48-object Industrial Actuator
  Station and an 88-object Generator Service Walkway. FluxBox run
  `20261205T172749Z-90b2b915`; StoryAI run
  `20261205T172854Z-b3d79ce2`.
- Final local regression: 107/107 tests PASS in 7.479 s.
- Protected reference suite: 16/16 tests and 1,051/1,051 assertions PASS on
  both workers. FluxBox run `20261205T173138Z-7ea784fe`; StoryAI run
  `20261205T173237Z-9e58fe94`.
- Hardware acceptance: 7/7 PASS on each worker, including CPU Cycles renders.
  FluxBox run `20261205T173441Z-3c3f326f`; StoryAI run
  `20261205T173456Z-2f759054`.
- Added `documentation/BAL005_MODELING.md` with imports, signatures, coordinate
  and attachment conventions, examples, validation behavior and limitations.

# BAL-003 Progress

**Status: COMPLETE — 2026-12-05**

- Implemented the persistent authenticated remote Blender worker service.
- Added immutable service deployment, exact toolkit pinning and integrity checks.
- Implemented Bubblewrap isolation, bounded tmpfs and cgroup-v2 enforcement.
- Added automated production acceptance and independent artifact validation.
- Corrected production defects through bal003-prod4.
- Corrected the final acceptance-client and local process-control test fixtures.
- Final local regression: 107/107 PASS in 7.567 seconds.
- FluxBox production acceptance: 31/31 PASS, exit 0.
- StoryAI production acceptance: 31/31 PASS, exit 0.
- Both workers passed 1051 reference assertions and all seven hardware checks.
- All mandatory isolation and resource-enforcement checks passed.
- Both production services are active and enabled at boot.
- Both APIs remain bound exclusively to 127.0.0.1:8765.
- Production evidence collected and checksum-verified on Nitro5Laptop.
- Original toolkit VERSION, references, tests and v1.0.0 tag preserved.
- Remaining limitations are documented in completion_report.md.
- BAL-004 is the next assignment.

# BAL-002 Progress

- Read `assignments/BAL-002.md`, `AGENTS.md`, existing release/remote/testing
  documentation and the baseline implementation.
- Confirmed annotated `v1.0.0` resolves to
  `254e1e5859570ebec1c48be3711a76ae45fae308` and did not modify the tag.
- Identified baseline gaps: rsync lacked the configured SSH options, transferred
  trees were not digest-verified, staging followed symlinks, Blender 4.5.17 was
  not enforced, and bytecode caches could be written into the toolkit.
- Added `assetlab/environment.py`, `assetlab/release.py`,
  `assetlab/deployment.py`, `scripts/bal_release.py` and `scripts/baladmin.py`.
  Packaging reads allowlisted committed Git objects only; installation requires
  root plus a trusted manifest digest, validates staging, publishes atomically,
  and keeps exact-version pinning separate from `current`.
- Hardened `assetlab/remote.py` with installed-job modes (`suite-installed`,
  `acceptance-installed`, `command-installed`), shared SSH/rsync options,
  post-transfer digest verification, symlink/special-file rejection, strict
  Blender enforcement, before/after release verification, release metadata and
  `PYTHONPYCACHEPREFIX` under job output.
- Added `tests/test_release_tooling.py`, `tests/runtime_probe.py` and expanded
  runner tests. Local suite: `Ran 55 tests ... OK`, exit 0.
- Built `v1.0.0` twice with byte-identical output:
  - archive `0550d77c...625c`
  - manifest `09cd00c2...819f`
  - content digest `872982d2...1cb3`
  - 56 files, 523,729 payload bytes.
- Installed v1.0.0 into read-only unprivileged fixture prefixes on FluxBox and
  StoryAI, activated `current`, and verified exact inventories.
- Ran installed fixture suite on both workers against the installed release:
  1,051 assertions each, 0 failures, Blender 4.5.17 LTS, integrity `PASS`
  before and after.
- Ran installed fixture acceptance on both workers: 7/7 checks each, including
  Cycles CPU render; integrity `PASS` before and after.
- Ran the runtime probe against read-only fixture releases on both workers:
  all edit/create/rename/delete/`current`-replace attempts denied, release
  inventory unchanged, job-output write allowed. These runs used `smithkt` and
  filesystem modes, so they are fixture tests, not `bal`-identity evidence.
- Fixed the known `KeyError: 'manifest_sha256'` defect: the remote release
  verifier now computes the manifest digest independently from the actual remote
  `RELEASE_MANIFEST.json` and returns it; the runner validates required fields
  and compares the digest against the trusted local expected value. Added a
  regression test class (`RemoteVerifyManifestDigestTests`).
- Re-ran the installed fixture suite on both workers after the fix: 1,051
  assertions each, 0 failures, integrity PASS before and after.
- Re-ran the installed fixture acceptance on both workers after the fix: 7/7
  checks each, integrity PASS before and after.
- Re-ran the runtime probe on both workers after the fix: 13/13 denial checks
  each, inventory unchanged, output write allowed.
- Local suite: 55 tests, OK, exit 0.
- An initial installed suite run correctly failed integrity verification because
  Blender wrote `__pycache__` into the fixture release. Redirecting
  `PYTHONPYCACHEPREFIX` to job output fixed the runner; subsequent runs passed
  with unchanged release digests.
- Wrote deployment/rollback/security documentation and owner commands. No
  production `/opt` install, `bal` user creation, sudo, commit, push, tag or
  publication was performed by the agent.
- Reviewed `documentation/DEPLOYMENT.md` and fixed a real issue: the runtime
  identity section used a hardcoded `BLENDER=/home/smithkt/.local/bin/blender`
  path inside a user's home directory. The documentation now requires Blender
  4.5.17 LTS to be installed in a location readable and executable by `bal`
  (for example `/opt/blender/4.5.17/blender`), owned by root, with no write
  access for `bal`, and explicitly forbids pointing `BLENDER` at a path inside
  any user's home directory. The runtime command now uses
  `BLENDER=/opt/blender/4.5.17/blender`.
- Corrected `documentation/DEPLOYMENT.md` to the actual production layout:
  Blender at `/opt/blender/4.5.17/blender`, toolkit at
  `/opt/blenderassetlab/versions/1.0.0`, active symlink
  `/opt/blenderassetlab/current`, root-only admin at
  `/opt/blenderassetlab/admin` (mode 0700), runtime probe at
  `/usr/local/lib/blenderassetlab/runtime_probe.py`, protected disposable fixture
  at `/opt/blenderassetlab/probe-fixture`, writable jobs at
  `/var/lib/blenderassetlab/jobs` and writable cache at
  `/var/lib/blenderassetlab/cache`.
- Fixed staging instructions to use unique `mktemp` directories, preserve
  relative paths with `rsync -R`, and exclude Python bytecode caches.
- Documented the admin directory root-owned mode 0700 and that admin commands
  requiring a working directory must enter it inside a privileged shell.
- Documented the successful production permission probe (13/13 on both workers)
  and installed acceptance procedures (1,051/1,051 suite and 7/7 acceptance on
  both workers, executed as `bal`).
- Provided administrator commands to collect actual production JSON reports
  from both workers into local `output/evidence/` directories. These reports are
  not fabricated; they must be copied from the workers by the administrator.

**Production deployment is complete on both workers.** The dedicated `bal`
runtime identity (UID 997, GID 998 `baljobs`) was created by the owner with no
sudo privileges and no deployment credentials. The production runtime permission
probe passed 13/13 on both workers, and the installed acceptance procedures
passed 1,051/1,051 suite and 7/7 acceptance on both workers, with release
integrity `PASS` before and after. Earlier fixture testing (unprivileged,
`smithkt`, uid 1000) is clearly distinguished from actual production testing.

Production evidence was collected from both workers and retained under
`output/evidence/BAL-002/FluxBox/` and
`output/evidence/BAL-002/StoryAI/`. All ten JSON reports passed SHA-256
verification. Generated evidence remains excluded from Git.

Final local regression testing passed 55/55 tests in 1.978 seconds.
The original VERSION, reference modules, reference tests and v1.0.0
tag remain unchanged.

**BAL-002 implementation and production acceptance: COMPLETE.**
Full worker execution isolation remains within BAL-003.

# BAL-001 Progress

- Read `assignments/BAL-001.md` and both project instruction files.
- Captured the 39-file pre-edit SHA-256 inventory in
  `documentation/IMPORT_INVENTORY.md`.
- Verified SSH access and Blender 4.5.17 LTS on FluxBox and StoryAI. The laptop
  has Blender 5.2.1, so execution evidence came from the two required workers.
- Confirmed the imported suite baseline on FluxBox before migration:
  1,032 module assertions + 19 integration assertions = 1,051 checks.
- Added `VERSION` / `assetlab.version`, repository-relative output handling,
  documentation, ignore rules and version/changelog files.
- Added `assetlab.remote` and `scripts/remote_test_runner.py`: staged source,
  unique remote workspaces, SSH `BatchMode`, rsync, timeouts, exit propagation,
  logs/reports retrieval and run manifests.
- Added laptop-side runner unit tests and a controlled remote probe fixture.
- Fixed three runner defects found during execution: OpenSSH warning parsing,
  missing `assetlab/` in the staged snapshot, and shell variable expansion for
  the acceptance Blender command.
- Ran the final suite and acceptance on both workers; both passed.
- Verified runner failure propagation (exit 7 preserved), distinct job
  directories/results, unavailable host handling (exit 255) and invalid
  configuration handling (exit 2).
- Verified the final source digest independently
  (`39b129fb...b61`, 46 files) and inspected Git status: no commits, no staged
  files, generated output and local worker config ignored.
- No commit, push, tag, release or GitHub change was performed.

Final evidence is listed in `completion_report.md`.
