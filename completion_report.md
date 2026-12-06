# BAL-008A Completion Report

**Assignment:** Saved-State Validation Integrity Follow-Up

**Status:** COMPLETE — incoming-state acceptance, pose restoration and all
requested regressions verified
**Updated:** 2026-12-05

## Root cause and behavior change

The prior `validate_assembly(manifest, pose)` path applied the declared default
pose, then the requested pose, before several component/joint/hydraulic checks.
`_apply_pose()` also repositioned actuator geometry from manifest-local frames.
Consequently, a saved blend with a detached articulated child, barrel or rod
could be corrected before its transforms were measured. A passing named-pose
report alone was not valid saved-asset acceptance evidence.

The validator now distinguishes:

- `validate_saved_assembly(manifest)`: read-only validation of the actual
  incoming scene. It does not apply poses or change transforms, hierarchy, mesh
  data or manifest data.
- `validate_pose_transition(manifest, pose)`: explicitly generates and measures
  a pose, then restores incoming object transforms by default, both after
  successful checks and when a later joint/pose operation fails.
- `validate_assembly(manifest, pose=None)`: compatibility API. Without `pose`
  it is read-only saved-state acceptance. With a pose it validates saved state
  first, then the generated transition, returning both subreports and failing
  overall if either stage fails. Existing top-level checks and measurement keys
  remain accessible.

Scene inventory tags on new component roots, joint markers, mate records and
actuator parts let the validator detect entire records removed from a manifest.
Older untagged BAL-008 files remain valid and backward compatible; without scene
inventory or an external expected-connection declaration, a completely omitted
record in an older manifest cannot be inferred.

## Saved/reopened corruption tests

`tests/modeling/test_saved_assembly_acceptance.py` saved and reopened six
corrupted `.blend` assets before calling read-only saved-state acceptance:

| Corruption | Saved-state measurement | Saved state | Declared-default transition | Legacy aggregate |
| --- | --- | --- | --- | --- |
| Displaced articulated child | Hinge origin error 0.250 m (tol. 0.00001 m) | FAIL | PASS | FAIL |
| Detached hydraulic barrel | Base mount error 0.150 m (tol. 0.020 m) | FAIL | PASS | FAIL |
| Displaced hydraulic rod | Rod mount error 0.140 m (tol. 0.020 m) | FAIL | PASS | FAIL |
| Rotated hydraulic rod | Axis error 12.00001° (tol. 1°); mount error 0.06794 m | FAIL | PASS | FAIL |
| Incorrect second-joint position | Hinge origin error 0.220 m (tol. 0.00001 m) | FAIL | PASS | FAIL |
| Passing metadata, detached barrel | Base mount error 0.180 m (tol. 0.020 m) | FAIL | PASS | FAIL |

This directly demonstrates that the declared default pose would otherwise
repair each corrupted transform, but cannot make saved-state acceptance pass.
The test also asserts unchanged transforms, hierarchy, mesh coordinates and
manifest content for successful and failing read-only validation; exact scene
restoration after successful and unsuccessful pose-transition validation; and
rejection of whole tagged component/joint/mate/actuator records omitted from a
manifest.

Focused module result: **46 assertions, 0 failures** on each worker:

- FluxBox: 5.839527 s, included in run `20261205T235052Z-f6614e24`.
- StoryAI: 3.998953 s, included in run `20261205T235052Z-072493c8`.

The actual saved blends and measured reports are under
`output/BAL-008A/saved-state-fixtures/` and
`output/BAL-008A/saved_assembly_acceptance.json`.

## Final cross-host regression results

All worker runs used Blender 4.5.17 LTS and staged digest
`27c8deaa26c430cd2757616cf8fec505c5490e13f5d7fcd4a5c7e377b4422d7d`.

| Verification | FluxBox | StoryAI |
| --- | --- | --- |
| Modeling | 23/23 scripts, 2,466 assertions, 0 failures; suite 67.322704 s, runner 73.220 s | 23/23 scripts, 2,466 assertions, 0 failures; suite 44.672639 s, runner 48.541 s |
| Modeling run | `20261205T235052Z-f6614e24` | `20261205T235052Z-072493c8` |
| Reference suite | 16/16, 1,051 assertions, 0 failures; runner 49.949 s | 16/16, 1,051 assertions, 0 failures; runner 37.583 s |
| Reference run | `20261205T235207Z-117f5260` | `20261205T235207Z-43f1ad1e` |
| Hardware acceptance | 7/7 checks, 0 failures; 4.030 s | 7/7 checks, 0 failures; 2.969 s |
| Acceptance run | `20261205T235207Z-65f9f356` | `20261205T235207Z-05f56aaa` |

The 2,466 modeling assertions comprise the unchanged 2,420 across the prior
22 module reports plus 46 BAL-008A acceptance assertions. Local regression:
**107 Python tests, 0 failures, 7.633 s**, exit code 0. (One nested negative
acceptance fixture deliberately emits a `FAIL` report; the unittest suite itself
finishes `OK`.)

## Scope and evidence

- Updated `documentation/BAL005_MODELING.md`, `progress.md` and the Unreleased
  `CHANGELOG.md` entry.
- `output/BAL-008A/README.md` and `regression_evidence.md` index the saved-state
  fixtures, reports, run manifests and logs.
- `VERSION` remains `1.1.0`. No commit, tag, push, deployment, software
  installation, service change or protected-installation access occurred.

# BAL-008 Completion Report

**Assignment:** Mechanical Assembly and Connection Integrity

**Status:** COMPLETE — diagnosis, reusable assembly API, independent validation,
demos and cross-host regressions passed
**Updated:** 2026-12-05

## Diagnosis

The preserved BAL-007 experiment was read in place and its saved blend was
opened by a read-only Blender 4.5.17 process in an isolated `/tmp` copy. Original
artifacts were not modified. Measured findings:

- BAL-007 directly assigned `obj.parent` after world-space construction for the
  upper assembly, bucket and hydraulic parts. This did not preserve world
  transforms and displaced the upper machinery by 1.550 m; the beacon was
  1.675 m off and all three hydraulic base mounts were 1.550 m from their arm
  attachments. This is consumer misuse.
- The BAL-007 validator checked only finite world translations. Its hydraulic
  checks passed a rigidly displaced cylinder, so alignment alone was not
  evidence of connection. This is a validation gap.
- v1.1.0 `articulated_assemblies.multi_segment_boom` read `matrix_world`
  immediately after creating empties, before a dependency-graph update. All four
  reproduced and saved joints collapsed to `(0.8, 0, 2.2)`. This is a toolkit
  defect, now corrected.
- The toolkit had no reusable component/attachment/joint/actuator/persistence
  facade and no measured independent connection validator. This was a missing
  capability.

Full evidence: `output/BAL-008/diagnosis.md`,
`output/BAL-008/bal007_diagnosis.json`.

## Implemented capabilities

`assetlab/modeling/mechanical_assembly.py` adds:

- named components with real roots, actual part references, world-preserving
  registration and stationary flags;
- named object-local attachment frames (+Z outward normal, +Y up hint), with
  part-local resolution and orthonormal frame validation;
- atomic `mate` with offset/twist, nested and rotated parent support, cycle
  rejection before mutation, and repeatable no-drift operation;
- fixed and revolute joints with parent-local origin/axis, limits and named
  default/alternate poses;
- multi-link pose evaluation with atomic invalid-pose rejection;
- `connect_actuator` between two moving components, reusing existing hydraulic
  barrel/rod geometry while keeping fixed physical lengths, mount alignment,
  positive engagement and stroke bounds;
- manifest save to a blend text datablock and optional JSON file, with explicit
  component, attachment, mate, joint, actuator, pose and tolerance data;
- `load_assembly` reconstruction against the saved scene without embedded
  scripts or hidden builder state.

`assetlab/modeling/assembly_validation.py` does not import the builder. It
resolves evaluated transforms and named geometry landmarks and reports measured
values, expected values, part identifiers, tolerances and failure reasons. It
checks component/part existence, parenting, attachment orthonormality, mates,
joint origins/axes/limits, stationary roots, descendant movement, hydraulic
mount error (<= 0.02 m), barrel/rod axis error (<= 1 degree), fixed lengths,
positive engagement, stroke bounds and closed-solid geometry. It validates
default and alternate poses, supports explicit motion validation, and restores
the incoming scene by default.

`articulated_assemblies.multi_segment_boom` and `_core.Assembly.set_parent` were
corrected in place with unchanged public signatures.

## Tests and mandatory negatives

- `test_mechanical_assembly.py`: 161 assertions, 0 failures.
- `test_assembly_validation.py`: 46 assertions, 0 failures.
- Mandatory negatives verified to fail for the expected reason: displaced
  child, wrong orientation, missing attachment, missing component, missing part,
  missing rod, invalid parent, disconnected actuator endpoint, misaligned rod,
  insufficient engagement, exceeded stroke, exceeded angle, and metadata that
  claims a correct connection while geometry is displaced.
- Positive coverage includes identity and non-axis-aligned frames,
  translated/rotated nested parents, compound components, repeated mating, fixed
  joints, two serial revolute joints, independent joint movement > 10 degrees,
  root movement, hydraulic extension/retraction, limit boundaries, multiple
  actuator sizes, save/reopen, repeatable poses, and evaluated finite,
  manifold, positive-volume geometry.

## Demonstrations

Both demos use only the public `MechanicalAssembly` API and contain no
hand-coded corrective transforms in the demo code.

| Demo | Configuration | Objects | Default / alternate / motion checks | FBX | GLB |
| --- | --- | ---: | --- | --- | --- |
| Industrial transfer linkage | Stationary plinth, two serial revolute links, fixed gripper, two actuators | 28 | 166 / 166 / 6 PASS | 14/14 PASS | 14/14 PASS |
| Deployable sensor mast | Rotated 28 deg Z / tilted 8 deg Y support, folding two-segment mast, fixed sensor head, one ram | 17 | 119 / 119 / 6 PASS | 14/14 PASS | 14/14 PASS |

Each demo has an editable `.blend`, manifest, default and alternate pose
evidence, independent reopened validation, a validated 640x480 CPU Cycles
studio preview, and a reimport report checking object count, dimensions, bounds,
triangles, signed volume, material presence and base colours. Reopened
validation confirmed the saved default state after default, alternate and motion
checks.

## Final regression evidence

| Verification | FluxBox | StoryAI |
| --- | --- | --- |
| Modeling suite | 22/22 tests, 2,420 assertions, 0 failures, 39.230196 s (runner 43.980 s) | 22/22 tests, 2,420 assertions, 0 failures, 38.965682 s (runner 42.285 s) |
| Modeling run | `20261205T231545Z-7f55e309` | `20261205T231545Z-dbbcf653` |
| Reference suite | 16/16, 1,051 assertions, 0 failures, runner 42.912 s | 16/16, 1,051 assertions, 0 failures, runner 37.213 s |
| Reference run | `20261205T231449Z-8f0ee85c` | `20261205T231449Z-281deedc` |
| Hardware acceptance | 7/7 checks, 0 failures, 3.955 s | 7/7 checks, 0 failures, 2.913 s |
| Acceptance run | `20261205T231532Z-7517c289` | `20261205T231526Z-4ebc3c22` |

Local Python regressions: **107 tests, 0 failures, 7.690 s** via
`python3 -m unittest discover -s tests -p 'test_*.py'`.

All worker runs used staged development code with digest
`f6d2f75d86d67493d8e3c0260e598dff8483805917fd6810109c4c9da8e9b94c` and
Blender 4.5.17 LTS. They did not use or modify the immutable v1.1.0
installation. Evidence is indexed in `output/BAL-008/README.md` and summarized
in `output/BAL-008/regression_evidence.md`.

## Scope and integrity

- `VERSION` remains `1.1.0`; no commit, push, tag, deployment, release, sudo or
  software installation was performed.
- Original reference modules/tests, preserved BAL-007 artifacts, worker
  infrastructure and protected installations were not modified.
- No new dependency, service, MCP, authentication, Docker or excavator-specific
  generator was introduced.
- Booleans continue to use the MANIFOLD solver only; no `EXACT` use was added.
- Existing APIs retain their signatures and the previous test coverage remains.

## Remaining limitations

- Articulation is deterministic constraint geometry, not physics, collision
  detection, inverse kinematics or engineering certification.
- Hydraulic validation is geometric (mounts, axes, fixed lengths, engagement,
  stroke), not fluid, pressure, contact or sealing simulation.
- FBX/GLB reimport is verified in Blender; Unreal Engine compatibility and
  exported dynamic behaviour were not tested. Internal meters correspond to 100
  Unreal centimeters.
- Procedural noise/bump materials are not faithfully preserved by GLB; the
  demos use scalar Principled materials for export fidelity.
- The owner review and any v1.2.0 release decision remain outstanding by design.

# BAL-006 Incremental Completion Report

**Assignment:** Extended Modeling Components

**Status:** COMPLETE — all eight groups and final cross-host acceptance passed
**Updated:** 2026-12-05

## Group 1 — Tracks and wheels

`assetlab/modeling/tracks_and_wheels.py` provides nine public functions for
smooth/treaded tires, road wheels, idlers, rollers, paired visual sprockets,
capsule paths, pitch-sampled link loops and suspension mounts. Track geometry
reports requested/actual pitch and exact closure error. Explicit axle and
world-space attachment conventions support non-axis-aligned configurations.
These are editable visual assets, not dynamic contact solutions or certified
mechanisms.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 341 | 0 | 2.828870 s | `20261205T175040Z-6fe73a85` |
| StoryAI | 4.5.17 LTS | 341 | 0 | 1.974032 s | `20261205T175053Z-ef766786` |

Both executions used the identical staged digest
`c8eb475d62b86830d98641c41fbfb2ae22c9c81bd2142be34c1a6a9c0351aef8`
and exited zero. Tests inspect real evaluated Blender geometry, manifoldness,
finite coordinates, positive signed volume, tread/link counts, arbitrary axes,
track-plane alignment, pitch, closure, tangent orientation, suspension
attachments and negative cases.

## Group 2 — Articulated assemblies

`assetlab/modeling/articulated_assemblies.py` provides five public builders for
limited pivot joints, end-collared boom segments, posed serial booms, pin
linkages and articulated arms. Relative poses rotate around an explicit world
axis; the result includes joint empties, parent hierarchy, analytic endpoints,
limits and attachment points. Optional actuators reuse BAL-005 hydraulic
engagement validation. Physics and inverse kinematics are intentionally out of
scope.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 115 | 0 | 0.827177 s | `20261205T175332Z-1c35fea7` |
| StoryAI | 4.5.17 LTS | 115 | 0 | 0.535689 s | `20261205T175345Z-11e8a47c` |

Both runs used digest
`d83f8b6e28b3715333086d0735cfa7f725bcdbe8cc3008ea41db6f43e173a15c`
and exited zero. Tests validate real solid geometry, relative-angle endpoint
math, pivot preservation, hierarchy, arbitrary axes, closed linkages, joint
limits, and actual hydraulic extension/engagement. Groups 3–8 and corrected
BAL-005 previews remain outstanding at this checkpoint.

## Group 3 — Hull geometry

`assetlab/modeling/hull_geometry.py` provides six public section validation,
profile, loft, taper, curve and shell functions. Oriented sections can vary in
size, center and normal but must retain equal vertex count and simple topology.
Open surfaces are explicitly tagged; closed hulls and radial-inset wall shells
are finite, manifold and outward wound. Radial thickness is not misrepresented
as a manufacturing-normal offset.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 36 | 0 | 0.213436 s | `20261205T175625Z-c3dec04f` |
| StoryAI | 4.5.17 LTS | 36 | 0 | 0.215718 s | `20261205T175635Z-f870d6a3` |

Both runs used digest
`c1677a065c73700ce8920c7c6fcdfd2c0f2547f12b95f8fbf6087e60d2f9791c`
and exited zero. Tests verify nonuniform and non-axis-aligned sections, curved
centers, caps, seams, exact radial vertex thickness, boundary counts, positive
signed volume, and rejection of self-intersection, unequal topology,
coincident sections and collapsed walls.

## Limited BAL-005 preview correction

The original saved blends were reopened from their retained isolated worker
jobs; neither source blend nor original preview was overwritten. Preview setup
removed only saved camera/light objects in memory. A SHA-256 digest covering all
mesh names, vertex coordinates, polygon indices and world transforms was
identical before and after setup.

| Asset | Meshes | Preserved materials | Render | Worker run |
| --- | ---: | --- | ---: | --- |
| Industrial Actuator Station | 48 | `ActuatorStationHoseRubber`, `ActuatorStationMetal`, `ActuatorStationPaint` | 46.474390 s | `20261205T175918Z-6e4b509e` |
| Generator Service Walkway | 88 | `GeneratorWalkwayMetal`, `GeneratorWalkwayPaint` | 37.150813 s | `20261205T180024Z-dec2652f` |

Both separate improved PNGs are 1280x960 Cycles CPU renders with 64 samples,
8 fixed threads, denoising, three-quarter orthographic framing (margin 1.18),
neutral gray background, key/fill/rim area lights and exposure 0.35. Programmatic
validation passed file integrity, exact dimensions, opaque alpha and non-uniform
pixel statistics. The images were not visually inspected.

- Actuator PNG: `output/remote-bal006/20261205T175918Z-6e4b509e/output/bal006/corrected_previews/industrial-actuator-station--standard--improved.png`
- Walkway PNG: `output/remote-bal006/20261205T180024Z-dec2652f/output/bal006/corrected_previews/generator-service-walkway--compact--improved.png`

## Group 4 — Cabling systems

`assetlab/modeling/cabling_systems.py` provides route validation, endpoint
connectors, cables, conduit envelopes, parallel bundles and clamps. Bend checks
measure tangent-length support for the requested circular-fillet radius;
reversing cusps are rejected. Curves can remain editable or become watertight
meshes. Conduit wall thickness is recorded layout intent because the visual
sweep models the outside envelope rather than a hollow wall.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 63 | 0 | 0.381119 s | `20261205T180024Z-689e4b62` |
| StoryAI | 4.5.17 LTS | 63 | 0 | 0.368328 s | `20261205T175918Z-bd2804d6` |

Tests verify route endpoints, supported bend radii, mesh validity, connector and
collar geometry, five-cable spacing and centering, arbitrary orientations,
editable curve mode and invalid/colliding/reversing routes.

## Group 5 — Modular connections

`assetlab/modeling/modular_connections.py` provides immutable attachment
frames, transformed frames, deterministic mating matrices/object placement,
bolt patterns, sockets, mounting plates and paired flanges. Local +Z is the
declared mating normal; source frames are object-local and targets world-space.
Offset and twist behavior is explicit.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 63 | 0 | 0.700963 s | `20261205T180334Z-8011a78f` |
| StoryAI | 4.5.17 LTS | 63 | 0 | 0.688193 s | `20261205T180346Z-59730243` |

Both used digest
`a2869035259659a2f8d7cfdb2aeb5119214228e3ab8c9c8d439a95e87632fd85`
and exited zero. Tests measure world-space origins/normals, orthonormality,
offset, twist, repeated deterministic placement, bolt radii/corners, socket and
plate relationships, bolt counts and flange validity. A focused run exposed
eight sub-micron degenerate edges after sequential MANIFOLD flange cuts; the
builder now dissolves only ≤1 μm degeneracies and requires the full closed-solid
validator to pass rather than weakening acceptance.

## Group 6 — Architectural components

`assetlab/modeling/architectural_components.py` provides modular walls, slabs,
columns, stairs, platforms and railings by reusing verified structural/access
parts. Wall openings are actual absent volume assembled from four non-overlap
solids. Stair rise/run and platform/rail attachments are explicit. No building
code, load, egress or accessibility certification is claimed.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 92 | 0 | 0.403599 s | `20261205T180625Z-c81819e6` |
| StoryAI | 4.5.17 LTS | 92 | 0 | 0.399662 s | `20261205T180625Z-fd878641` |

Both used digest
`842f25f13d40001babfe1f264c19d8bb7057a28f85c0d9aed8a6ee72743485e6`
and exited zero. Tests cover rotated wall openings, plain walls, tilted slab top
planes, two column sections, nine measured steps, platform rail relationships,
path railings and invalid dimensions/orientations. Every intended solid passes
finite/manifold/positive-volume validation.

## Group 7 — Containers and tanks

`assetlab/modeling/containers_and_tanks.py` provides hollow-panel crates,
split-door cargo containers, flat/rounded-end cylindrical tank assemblies,
reinforcement hoops, mounting saddles and open-bore access fittings. Rounded
heads remain separate editable ellipsoids. Tanks are visual assets without
pressure rating; access ports model an open neck/flange but explicitly do not
boolean-cut the tank wall.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 125 | 0 | 0.808411 s | `20261205T180939Z-fe5b9317` |
| StoryAI | 4.5.17 LTS | 125 | 0 | 0.818456 s | `20261205T180939Z-14dfed54` |

Both used digest
`84bc548a65104849a466dd309cb1e2ac22eac8ef68e41575a153bb9ace57ec96`
and exited zero. Tests measure wall/inner dimensions, door gap, rib and hoop
counts, tank overall length/axis/endpoints, flat and rounded variations, saddle
placement, port bore/count semantics and every closed part's finite manifold
positive-volume geometry. Access-flange micro-degeneracies receive the same
≤1 μm cleanup plus mandatory full validation as Group 5 flanges.

## Group 8 — Tooling components

`assetlab/modeling/tooling_components.py` provides modular attachment sockets,
open visual excavator buckets, two-jaw grippers, radial claws and segmented
visual augers. Bucket tooth counts and gripper/claw poses are explicit;
attachment points and axes use the same conventions as earlier groups. No
digging/contact simulation, strength analysis or engineering certification is
claimed.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 211 | 0 | 1.373669 s | `20261205T181200Z-4b42a0ed` |
| StoryAI | 4.5.17 LTS | 211 | 0 | 0.931025 s | `20261205T181200Z-a8543a35` |

Both used digest
`745ac520235d40a7d10194914b3450d891c370ac02184c43ca45891ca8775c76`
and exited zero. Tests validate two bucket sizes/tooth counts, mount alignment,
gripper jaw and tooth relationships, arbitrary-axis five-finger claw geometry,
a 50-flight-segment auger, every returned closed solid and invalid inputs.

## Combined demonstration

`tests/modeling/build_extended_demo.py` builds a tracked articulated utility
machine using tracks/wheels, an oriented hull, serial boom, correctly mated
bucket, tank, routed cable and modular mounting plate. The final correction
places the bucket's mount—not its body origin—at the arm tool attachment.

| Worker | Objects | Track links | Attachment error | Pipeline | Time | Run ID |
| --- | ---: | --- | ---: | --- | ---: | --- |
| FluxBox | 148 | 50 + 50 | 0.0 m | PASS | 7.153126 s | `20261205T181359Z-b4bcb873` |
| StoryAI | 148 | 50 + 50 | 0.0 m | PASS | 4.859507 s | `20261205T181359Z-5be16400` |

Both produced an editable `.blend`, FBX, GLB, 384x288 non-uniform opaque PNG
and independent validation JSON. GLB reimport recovered and compared the actual
geometry/materials successfully. Blender reimport was verified; Unreal was not.
The images were programmatically validated and not visually inspected.

FluxBox artifacts:
`output/remote-bal006/20261205T181359Z-b4bcb873/output/bal006/demo/tracked-articulated-utility-machine--bal006/`

## Final acceptance

| Verification | FluxBox | StoryAI |
| --- | --- | --- |
| Expanded modeling suite | 20/20 tests, 2,213 assertions, 0 failures, 34.103791 s | 20/20 tests, 2,213 assertions, 0 failures, 33.886994 s |
| Modeling run | `20261205T181438Z-635b1354` | `20261205T181438Z-dff7b3cd` |
| Reference suite | 16/16 tests, 1,051 assertions, 0 failures | 16/16 tests, 1,051 assertions, 0 failures |
| Reference run | `20261205T181531Z-b74c9c5d` | `20261205T181531Z-0dcd24ac` |

The final code/test snapshot digest used by the aggregate modeling, demo and
reference runs was
`d5377ecef8fbcaac82abc75cf7ac8ec863e5d929dfb8a7dd8ba57167080ecf59`.
The laptop-side non-Blender regression passed 107 tests plus 22 subtests in
7.66 seconds. The original 12 BAL-005 modeling tests retain all 1,167 reported
assertions; the eight new independent modules add 1,046 for a 2,213 assertion
aggregate. The implementation exports 50 new public functions plus the
`AttachmentFrame` result type across eight new modules.

## Scope and integrity

- All requested BAL-006 groups are implemented in priority order and verified
  independently before proceeding.
- All requested baseline modeling functionality and tests remain present.
- New Boolean-dependent geometry uses the MANIFOLD solver inherited from the
  verified BAL-005 APIs; `EXACT` does not appear in new modeling code/tests.
- `VERSION`, original reference modules/tests, accepted worker implementation
  and protected production installations were not modified.
- No external assets/code, new dependencies, MCP, authentication, service or
  infrastructure work was introduced.
- No commit, push, tag, deployment or release was performed.

# BAL-005 Completion Report

**Assignment:** Advanced Procedural Modeling Toolkit

**Status:** COMPLETE — implementation and cross-host verification passed
**Completed:** 2026-12-05

## Verified implementation

Group 1 provides ten public structural builders in
`assetlab/modeling/structural_components.py`. All generated individual parts
are editable closed solids; compound structures remain separate objects with
component references and world-space attachment points.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 101 | 0 | 0.422350 s | `20261205T164638Z-cd6e3bae` |
| StoryAI | 4.5.17 LTS | 101 | 0 | 0.413340 s | `20261205T164721Z-b2a254a9` |

The focused test validates real evaluated Blender geometry, manifold topology,
finite coordinates, positive signed volumes, multiple sizes and arbitrary
orientations, expected component/attachment relationships, and invalid inputs
that must not create scene objects. Both remote runner invocations exited 0.

## Incremental verification history

The following group records were written as implementation progressed. Final
aggregate, demonstration and regression evidence appears after Group 12.

## Group 2 verification

`assetlab/modeling/armor_panels.py` provides arbitrary polygonal and beveled
plates, layered stacks, MANIFOLD-only circular/rectangular cutouts, recessed
plates with optional inserts, segmented plating, and mounting bosses or holes.
The tests compare cut geometry with analytically expected volume and validate
every returned solid and assembly relationship.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 61 | 0 | 0.351769 s | `20261205T165138Z-30a0e151` |
| StoryAI | 4.5.17 LTS | 61 | 0 | 0.366070 s | `20261205T165153Z-24acc9b3` |

Both runner invocations exited 0. Final combined artifacts remain outstanding.

## Group 3 verification

`assetlab/modeling/mechanical_components.py` adds arbitrary-axis shafts,
collars, bushings, bearing housings, pin joints, hinges, flanges with actual
bolt holes, couplings, visual spur gears and visual sprockets. Gear and sprocket
objects are explicitly marked visual-only and are not manufacturing profiles.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 79 | 0 | 0.900604 s | `20261205T165554Z-ad77b63a` |
| StoryAI | 4.5.17 LTS | 79 | 0 | 0.583197 s | `20261205T165608Z-f780a406` |

Both executions validated real closed solids, positive signed volumes,
arbitrary axes, tooth counts/derived pitch radius, component relationships and
negative input cases, and exited 0. Groups 4–12 remain outstanding.

## Group 4 verification

`assetlab/modeling/surface_detailing.py` adds solid fasteners and patterns,
through-slotted vents, editable louvers and grilles, validated recessed seams,
raised ribs and compound recessed access details.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 118 | 0 | 0.606707 s | `20261205T165937Z-e414183b` |
| StoryAI | 4.5.17 LTS | 118 | 0 | 0.593462 s | `20261205T170010Z-c28b22b4` |

Both executions exited 0 after validating every returned solid, component
counts, density controls, real volume removal for slots/seams and invalid-input
behavior. Groups 5–12 remain outstanding.

## Group 5 verification

`assetlab/modeling/surface_placement.py` establishes the explicit convention
local +Z = supplied normal/direction, supplies stable frames and point/segment
alignment, copy-based linear/grid/radial patterns, and typed raycast results
with configurable return-or-raise miss behavior.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 45 | 0 | 0.263499 s | `20261205T170223Z-e36954c4` |
| StoryAI | 4.5.17 LTS | 45 | 0 | 0.260933 s | `20261205T170239Z-6f8b5ef6` |

Tests cover frame handedness, arbitrary directions, fitted segments, linked
and unlinked copies, all radial orientation modes, actual evaluated ray hits,
explicit misses, no-move-on-miss and negative inputs. Groups 6–12 remain.

## Group 6 verification

`assetlab/modeling/hydraulic_systems.py` adds barrels, rods with measurable
engagement, end caps, clevis/pin mounts, articulated cylinders whose extension
is derived from endpoint distance, and editable or watertight-mesh hoses with
fittings.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 116 | 0 | 0.517047 s | `20261205T170535Z-ac9edede` |
| StoryAI | 4.5.17 LTS | 116 | 0 | 0.507650 s | `20261205T170620Z-48538959` |

Tests build closed, mid-stroke and near-full-stroke states, measure extension,
engagement, endpoints and increasing rod length, validate all solids, and test
curve/mesh hose modes plus invalid states. Groups 7–12 remain.

## Group 7 verification

`assetlab/modeling/industrial_materials.py` adds configurable painted steel,
bare and worn metals, rubber, glass, emissive indicators and a standard palette.
Procedural presets carry explicit baking/export limitation metadata.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 46 | 0 | 0.415422 s | `20261205T170909Z-bcf0de86` |
| StoryAI | 4.5.17 LTS | 46 | 0 | 0.265996 s | `20261205T170924Z-c2e1ca98` |

Tests inspect Blender 4.5 Principled inputs, procedural noise/bump nodes,
material tags, seven-preset palette uniqueness, actual mesh assignments and
invalid-input no-side-effect behavior. Groups 8–12 remain.

## Group 8 verification

`assetlab/modeling/cooling_systems.py` adds radiators, multi-row heat
exchangers, arbitrary-axis fans with annular housings, rectangular hollow ducts
and combined slotted vent/duct assemblies.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 150 | 0 | 1.169129 s | `20261205T171155Z-b76e2888` |
| StoryAI | 4.5.17 LTS | 150 | 0 | 0.794473 s | `20261205T171245Z-c8c13dc0` |

Every returned part was checked as a closed positive-volume solid; tests also
verify configurable density, component counts, attachments, arbitrary axes and
invalid inputs. Groups 9–12 remain.

## Group 9 verification

`assetlab/modeling/power_systems.py` adds equipment mounts, arbitrary-axis
finned motors, fan-cooled generators and mounted power units with couplings and
named mechanical/electrical/cooling attachments.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 200 | 0 | 1.401490 s | `20261205T171447Z-55a0132c` |
| StoryAI | 4.5.17 LTS | 200 | 0 | 0.942026 s | `20261205T171501Z-ce47517e` |

Tests validate every solid in motors, generators and both power-unit variants,
plus component counts, attachments and invalid inputs. Groups 10–12 remain.

## Group 10 verification

`assetlab/modeling/access_systems.py` adds framed doors/hatches with actual
hinge-axis rotation, arbitrary-endpoint ladders, path handrails, supported
walkways and removable polygon access panels with bosses or holes.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 190 | 0 | 1.274666 s | `20261205T171707Z-bd66270e` |
| StoryAI | 4.5.17 LTS | 190 | 0 | 0.858196 s | `20261205T171730Z-a2c506f9` |

Tests validate closed/open door transforms, every solid part, rungs/posts,
one/two-sided assemblies, mounting modes and invalid inputs. Groups 11–12
remain.

## Group 11 verification

`assetlab/modeling/asset_finishing.py` adds signed normal checks, disposable
evaluated-mesh validation, measured duplicate-by-default cleanup, explicit
in-place opt-in, material management, bounds and collection finishing. Failed
cleanup candidates and reports are retained on `FinishingError`.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 32 | 0 | 0.423633 s | `20261205T172130Z-59cccfcf` |
| StoryAI | 4.5.17 LTS | 32 | 0 | 0.272157 s | `20261205T172150Z-92b316a3` |

Tests cover inverted winding, modifier-evaluated topology, loose-vertex cleanup
without source mutation, explicit in-place cleanup, retained failed candidates,
material replacement, bounds and full finishing. Group 12 remains.

## Group 12 verification

`assetlab/modeling/asset_pipeline.py` adds deterministic naming, collection
organization, studio preview setup and a strict pipeline producing editable
blend, FBX, GLB, validated PNG and JSON metadata. GLB is reimported and compared
against source geometry and materials; this does not claim Unreal testing.

| Worker | Blender | Assertions | Failures | Test time | Run ID |
| --- | --- | ---: | ---: | ---: | --- |
| FluxBox | 4.5.17 LTS | 29 | 0 | 0.806693 s | `20261205T172451Z-0f628578` |
| StoryAI | 4.5.17 LTS | 29 | 0 | 0.526376 s | `20261205T172505Z-9f9db715` |

Both executions produced and checked non-empty `.blend`, `.fbx`, `.glb`, `.png`
and validation JSON files. Pre-export validation, exact reimported bounds,
triangles, signed volume, material presence/color and deterministic naming all
passed. All twelve implementation groups are now independently verified.

## Final aggregate verification

| Verification | FluxBox | StoryAI |
| --- | --- | --- |
| Modeling suite | 12/12 tests, 1,167 assertions, 0 failures, 29.458362 s | 12/12 tests, 1,167 assertions, 0 failures, 19.396267 s |
| Modeling run | `20261205T173010Z-92ad8972` | `20261205T173051Z-6d270441` |
| Reference suite | 16/16 tests, 1,051 assertions, 0 failures | 16/16 tests, 1,051 assertions, 0 failures |
| Reference run | `20261205T173138Z-7ea784fe` | `20261205T173237Z-9e58fe94` |
| Hardware acceptance | 7/7 PASS, CPU Cycles | 7/7 PASS, CPU Cycles |
| Acceptance run | `20261205T173441Z-3c3f326f` | `20261205T173456Z-2f759054` |

The final local non-Blender regression passed 107/107 tests in 7.479 seconds.
All reported remote executions used Blender 4.5.17 LTS and returned exit code
zero. The aggregate modeling runs used the same staged source digest
`3d5b7ce34e2e5247520c0c8386f918fe3fa3d6cc528c1a7c30cd60effeae0558`.

## Combined asset demonstrations

`tests/modeling/build_industrial_demo.py` builds two distinct configurations:

- Industrial Actuator Station: a mounted hydraulic actuator and vented power
  enclosure, 48 source objects, 48/48 objects recovered and 14/14 comparison
  checks passed on GLB reimport.
- Generator Service Walkway: a generator installation with framed access,
  walkway and cooling components, 88 source objects, 88/88 objects recovered
  and 14/14 comparison checks passed on GLB reimport.

Each configuration produced an editable `.blend`, FBX, GLB, non-uniform PNG
preview and independent JSON validation report on both workers. FluxBox run
`20261205T172749Z-90b2b915` completed the assets in 1.703349 s and 2.268519 s;
StoryAI run `20261205T172854Z-b3d79ce2` completed them in 1.209956 s and
1.508168 s. Preview validation used file integrity, dimensions, alpha and pixel
statistics; the images were not visually inspected.

## Scope and integrity

- New code is isolated under `assetlab/modeling`; new tests are under
  `tests/modeling`.
- Existing reference modules, original reference tests, `VERSION`, production
  installations and BAL-004 were not modified.
- Boolean operations use the MANIFOLD solver with operand/result validation;
  the EXACT solver is never used.
- Internal units are meters. FBX/GLB files were reimport-tested in Blender;
  Unreal compatibility was not independently tested.
- No commit, push, tag, deployment or production release was performed.
- Public API guidance, examples, conventions and limitations are documented in
  `documentation/BAL005_MODELING.md`.

# BAL-003 Completion Report

**Assignment:** Remote Blender Worker Service
**Completed:** 2026-12-05
**Final result:** PASS — implementation, production deployment and acceptance complete.
**Production service version:** bal003-prod4

## 1. Implemented functionality

- Authenticated, versioned HTTP API and OpenAPI specification.
- Persistent SQLite job queue and enforced job lifecycle.
- Exact installed toolkit version pinning and integrity verification.
- Reference suite, hardware acceptance and submitted Blender Python jobs.
- Job cancellation, execution timeouts and interrupted-job recovery.
- Safe artifact inventory, SHA-256 verification and authenticated retrieval.
- Bubblewrap filesystem, user, PID and network isolation.
- Hard aggregate writable-storage limits using bounded tmpfs.
- Delegated cgroup-v2 memory and PID enforcement.
- Process-tree termination and descendant cleanup.
- Immutable, versioned service-code deployment and rollback tooling.
- Dedicated unprivileged balworker service account.
- Hardened systemd service and production acceptance client.

## 2. Production deployment

Both FluxBox and StoryAI run:

- Ubuntu 22.04.5 LTS.
- Blender 4.5.17 LTS.
- Bubblewrap 0.6.1.
- Protected BlenderAssetLab toolkit v1.0.0.
- Worker service bal003-prod4.
- Dedicated balworker account.
- HTTP API bound exclusively to 127.0.0.1:8765.
- One concurrent job per worker by default.

Production service code is installed under:

    /opt/blenderassetlab-worker/versions/bal003-prod4

The active service symlink resolves to that immutable installation.

Both systemd services are active and enabled at boot.
Actual reboot recovery has not been tested.

Privileged installation and service activation were performed by the owner.

## 3. Final verification

| Verification | FluxBox | StoryAI |
| --- | --- | --- |
| Production acceptance | 31/31 PASS | 31/31 PASS |
| Reference assertions | 1051/1051 | 1051/1051 |
| Hardware acceptance | 7/7 | 7/7 |
| Asset generation | PASS | PASS |
| Independent asset validation | PASS | PASS |
| Artifact checksum verification | PASS | PASS |
| Authentication and input validation | PASS | PASS |
| Filesystem and network isolation | PASS | PASS |
| CPU, memory, PID and storage limits | PASS | PASS |
| Timeout and cancellation cleanup | PASS | PASS |
| Unsafe artifact rejection | PASS | PASS |
| Toolkit integrity before and after | PASS | PASS |
| Acceptance exit status | 0 | 0 |

Combined production acceptance: 62/62 PASS.
No mandatory checks failed or were blocked.

Final local regression: 107/107 PASS in 7.567 seconds.

## 4. Production corrections

The production review identified and corrected:

- Bubblewrap 0.6.1 incompatibility with the --size option.
- Delegated cgroup initialization and the no-internal-process rule.
- Acceptance-client API envelope parsing.
- ProcSubset compatibility with Bubblewrap.
- Trusted-runner command construction.
- Artifact streaming and unsafe-node diagnostics.
- Descriptor-access probe semantics.
- Aggregate-memory enforcement verification.
- Hardware acceptance report schema validation.
- UID-wide RLIMIT_NPROC interference with per-job PID enforcement.
- CPU acceptance workload startup timing.
- Local process-control fixture dependence on existing desktop UID tasks.

Historical root-cause documentation is retained.

The final acceptance-client corrections did not require another
production service-code revision.

## 5. Approved service snapshot

Service version: bal003-prod4
Snapshot inventory: 18 files.

Archive SHA-256:

    d8e7b397bb28b7557ef1c9255b81703d95d1585224e91f59eeb7cce4a02f4791

Inventory SHA-256:

    2214d0b79f81d219b241ac5921437186d5af9437be90c383864970fa75fba3af

Final acceptance-client SHA-256:

    3a747053841fee6b07cb0ad82c4ae1c26c3d7fdadce007c288bce9f5864a1ee9

## 6. Production evidence

Evidence is retained under output/evidence/BAL-003/.

Final FluxBox acceptance report SHA-256:

    2ab7a6b307d3bdb5c86a90b583155ebe96f7dfe0bda410b13dc78b2e2094d1e8

Final StoryAI acceptance report SHA-256:

    790255da967b026ee14ee4ad7039948594187f29ec53a989caefd2cf1a8840e6

Both reports were collected and independently checksum-verified
on Nitro5Laptop. The evidence inventory also includes earlier
integration evidence, final toolkit integrity reports, acceptance
logs and the final local regression log.

Generated evidence remains excluded from Git.

## 7. Protected toolkit

VERSION remains 1.0.0.

The original v1.0.0 tag resolves to:

    254e1e5859570ebec1c48be3711a76ae45fae308

The protected 56-file toolkit inventory remains unchanged on both
workers. Original reference modules, reference tests and hardware
acceptance implementation remain unchanged by BAL-003.

## 8. Remaining limitations

- HTTP remains loopback-only; remote clients require SSH tunneling
  or a separately reviewed secure transport.
- Successful security probes do not establish absolute sandbox security.
- CPU time limits are per-process; wall timeout and cgroup cleanup
  constrain the complete job lifecycle.
- Persistent storage retention and capacity require operational monitoring.
- SQLite connection lifecycle warnings remain a maintenance item.
- Automatic service startup following an actual reboot is untested.
- Client/OpenCode integration is deferred to BAL-004.

## 9. Final disposition

BAL-003 implementation and production acceptance: COMPLETE.

Both production workers are ready for BAL-004 client integration.
No additional production service revision is required by the
completed acceptance results.

# BAL-002 Completion Report

**Assignment:** Versioned toolkit deployment and protection
**Result:** Implemented, verified in unprivileged fixtures, and **deployed to
production on both workers**. Production deployment was performed by the owner
with root privileges; the agent did not execute `sudo` or modify either worker.
Nothing was committed, pushed, tagged or published.

## 1. What changed

| Area | Files |
| --- | --- |
| Blender requirement | `assetlab/environment.py` |
| Deterministic packaging | `assetlab/release.py`, `scripts/bal_release.py` |
| Install/activate/rollback | `assetlab/deployment.py`, `scripts/baladmin.py` |
| Remote hardening | `assetlab/remote.py` (SSH/rsync options, transfer digest, installed jobs, release verification, bytecode redirect) |
| Test runners | `tests/run_reference_suite.py`, `tests/blender_acceptance.py` (strict Blender 4.5.17, release context) |
| Tests/probe | `tests/test_release_tooling.py`, `tests/runtime_probe.py`, `tests/test_remote_runner.py` |
| Documentation | `documentation/DEPLOYMENT.md` (new), `RELEASE.md`, `REMOTE_EXECUTION.md`, `TESTING.md`, `SETUP.md`, `LIMITATIONS.md`, `README.md`, `CHANGELOG.md` |

Packaging reads allowlisted blobs from committed Git objects, never the working
tree. The allowlist is `VERSION`, `README.md`, `AGENTS.md`, `CHANGELOG.md`,
`assetlab/`, `references/`, `tests/` and `documentation/`. Installation requires
root, a trusted manifest digest, validated staging, verification and atomic
publication. Existing versions are never overwritten. Activation and rollback
select exact verified versions and replace only a root-owned `current` symlink.

## 2. Approved package

Built from `v1.0.0` at commit `254e1e5859570ebec1c48be3711a76ae45fae308`:

| Field | Value |
| --- | --- |
| Files / payload | 56 / 523,729 bytes |
| Archive SHA-256 | `0550d77c226e8e3f974d1a83cc1bd637884c545ea033c19d2f45bec45975625c` |
| Manifest SHA-256 | `09cd00c28a87a1f267e23442d1fcf3b8e682a9ab59ace829111c71361585819f` |
| Content digest | `872982d2221b091b14c3c76ecdb29b9de639dccbf8d6e335e34664631a921cb3` |
| Required Blender | 4.5.17 LTS |

Two independent builds produced byte-identical archive and manifest bytes.
`bal_release.py verify` returned `PASS` (exit 0) with the digest above. Evidence:
`output/releases/`, `output/release_build.json`, `output/release_verify.json`.

## 3. Local verification

```bash
timeout --kill-after=5s 180s python3 -m unittest discover \
  -s tests -p 'test_*.py' -v
```

Actual result: **55 tests, OK, exit 0** (1.868 s). Log:
`output/local_unit_tests_bal002.log`.

Coverage includes deterministic rebuilds, tag/commit identity, trust-anchor
mismatch, committed symlinks, malicious archives (extra/missing/tampered,
absolute, traversal, duplicate, symlink, special, version mismatch), fixture
install/activate/list/duplicate rejection, failed activation preserving
`current`, exact pinning, rollback, missing/extra installed files, non-root
production rejection, mode-based runtime probe denial and job-output write,
strict Blender parsing, transfer failure, source symlink rejection and shared
SSH options.

## 4. Remote fixture evidence (not production)

An unprivileged v1.0.0 release was installed into a disposable prefix on each
worker:

```text
/home/smithkt/.cache/blenderassetlab/fixtures/bal-v1.0.0/prefix
```

`baladmin.py install --allow-unprivileged-fixture` required the trusted manifest
digest and reported 56 files, then activation and `verify-prefix` returned
`PASS`. The installed tree was made read-only for the probe. It is owned by
`smithkt`, so this is **not** a protected production deployment.

Commands (run locally; worker names resolve through `config/workers.json`):

```bash
python3 scripts/remote_test_runner.py --worker fluxbox --job suite-installed \
  --release-version 1.0.0 \
  --release-root /home/smithkt/.cache/blenderassetlab/fixtures/bal-v1.0.0/prefix \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --output-dir output/remote

python3 scripts/remote_test_runner.py --worker storyai --job suite-installed \
  --release-version 1.0.0 \
  --release-root /home/smithkt/.cache/blenderassetlab/fixtures/bal-v1.0.0/prefix \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --output-dir output/remote
```

The same form with `--job acceptance-installed` ran the hardware suite.

| Worker | Job | Result | Evidence |
| --- | --- | --- | --- |
| FluxBox | suite-installed | PASS, 1,051 assertions (1,032 + 19), 0 failures | `output/remote/20261204T134835Z-7259bc1f/` |
| StoryAI | suite-installed | PASS, 1,051 assertions (1,032 + 19), 0 failures | `output/remote/20261204T135011Z-bf1fb24a/` |
| FluxBox | acceptance-installed | PASS, 7/7 checks, 3.58 s | `output/remote/20261204T135109Z-8b950840/` |
| StoryAI | acceptance-installed | PASS, 7/7 checks, 2.91 s | `output/remote/20261204T135143Z-6b864d43/` |

All four runs reported Blender 4.5.17 LTS, exact release version/commit, exit
code 0 and release integrity `PASS` before and after. Acceptance checks passed:
Geometry Creation, Boolean Operations (MANIFOLD), Material Assignment, FBX
Export, GLB Export, Blender Project Save and Cycles CPU Render.

The runtime probe ran against the read-only fixture on both workers:

| Worker | Probe result | Details |
| --- | --- | --- |
| FluxBox | PASS, uid 1000 (`smithkt`) | 13/13 denial checks, inventory unchanged, output write allowed |
| StoryAI | PASS, uid 1000 (`smithkt`) | 13/13 denial checks, inventory unchanged, output write allowed |

Evidence: `output/evidence/runtime_probe_{fluxbox,storyai}_fixture.json` (re-run
after the manifest-digest fix). These are mode-denial fixture tests, **not**
dedicated-identity tests.

### Defect found and corrected

The first installed suite run on both workers correctly returned `FAIL`: release
verification found unexpected `__pycache__` files in the installed tree. Blender
ignored the bytecode-suppression environment sufficiently to write `.pyc` files.
The runner now exports `PYTHONPYCACHEPREFIX` into job output; the release digest
stayed unchanged in all subsequent runs. The failing runs are retained as
evidence that post-job integrity verification rejects an unexpected file
(`output/remote/20261204T131452Z-7389c3a0/` and
`output/remote/20261204T131452Z-e2f8595f/`).

A second defect was found during installed-job regression testing: the remote
release verifier did not return `manifest_sha256`, so the runner's
`before["manifest_sha256"]` comparison raised `KeyError`. The verifier now
computes the manifest digest independently from the actual remote
`RELEASE_MANIFEST.json` and returns it; the runner validates the required fields
(`version`, `commit`, `file_count`, `content_digest_sha256`, `archive_sha256`,
`manifest_sha256`) and compares the digest against the trusted local expected
value. Missing, malformed or mismatched fields cause an explicit failure. A
regression test class (`RemoteVerifyManifestDigestTests`) covers the defect.

## 5. Production deployment (owner-run, both workers)

Production deployment was performed by the owner with root privileges on both
workers. The agent did not execute `sudo` or modify either worker.

### 5.1 Production layout

| Path | Owner | Mode | Purpose |
| --- | --- | --- | --- |
| `/opt/blender/4.5.17/blender` | root | 0755 | Blender 4.5.17 LTS executable |
| `/opt/blenderassetlab/versions/1.0.0/` | root | 0755 | Installed toolkit release |
| `/opt/blenderassetlab/current` | root | symlink | Active release (`versions/1.0.0`) |
| `/opt/blenderassetlab/admin/` | root | 0700 | Root-only administration tooling |
| `/usr/local/lib/blenderassetlab/runtime_probe.py` | root | 0644 | Readable runtime probe |
| `/opt/blenderassetlab/probe-fixture/` | root | 0755 | Disposable root-owned probe fixture |
| `/var/lib/blenderassetlab/` | root:baljobs | 0750 | Runtime parent directory |
| `/var/lib/blenderassetlab/jobs/` | bal:baljobs | 0750 | Writable job output |
| `/var/lib/blenderassetlab/cache/` | bal:baljobs | 0750 | Writable cache |

The dedicated runtime identity is `bal` (UID 997, GID 998 `baljobs`), a system
account with no sudo privileges and no deployment credentials.

### 5.2 Production verification results

| Worker | Suite | Acceptance | Probe | Integrity |
| --- | --- | --- | --- | --- |
| FluxBox | 1,051/1,051 | 7/7 | 13/13 | PASS before and after |
| StoryAI | 1,051/1,051 | 7/7 | 13/13 | PASS before and after |

Both workers reported Ubuntu 22.04.5 LTS, Blender 4.5.17 LTS, BlenderAssetLab
v1.0.0, dedicated runtime account `bal` (UID 997, GID 998 `baljobs`), no sudo
privileges, runtime permission protection 13/13 passed, reference and integration
assertions 1,051/1,051 passed, hardware acceptance 7/7 passed, release inventory
56 files unchanged after testing, and final release integrity verification PASS.

### 5.3 Production evidence collection

Production evidence was collected from both workers and retained under
`output/evidence/BAL-002/FluxBox/` and
`output/evidence/BAL-002/StoryAI/`. All ten JSON reports passed SHA-256
verification. Generated evidence remains excluded from Git.

Each worker's evidence directory contains:

- runtime_probe_report.json
- runtime_write_probe.json
- suite_report.json
- acceptance_report.json
- release_integrity.json
- SHA256SUMS

The original production reports remain unchanged on both workers.
Final local regression testing passed all 55 tests in 1.978 seconds.

**Final BAL-002 acceptance: PASS.**

## 6. Verified vs. not verified

- **Verified by execution:** local 55-test suite; deterministic package build and
  verify; unprivileged fixture install/activate/verify on both workers; installed
  fixture suite (1,051 each) and acceptance (7/7 each) with before/after
  integrity; mode-based runtime probe on both workers; production runtime
  permission probe (13/13 each); production installed acceptance (1,051/1,051
  suite and 7/7 acceptance each) executed as `bal`.
- **Verified by inspection:** Git tag/commit identity; v1.0.0 package inventory;
  archive and manifest rules; deployment parent/root ownership checks in code;
  documentation and ignore coverage.
- **Verified by administrator:** production JSON reports collected from both
  workers into `output/evidence/BAL-002/`. All ten JSON reports passed
  SHA-256 verification. Final local regression tests passed 55/55.
  The original v1.0.0 tag and reference implementation remain unchanged.
- **Not claimed:** commit/tag/publication, daemon/service creation, worker
  sandboxing or full remote job isolation (BAL-003).

## 7. Boundaries honored

No `sudo`, account change, system package installation, Git commit/push/tag,
GitHub publication or original SpaceAssetLab modification was performed by the
agent. Remote changes were limited to the isolated fixture and run workspaces
under `~/.cache/blenderassetlab/`. No orphaned test processes were left running.

# BAL-001 Completion Report

**Assignment:** Repository foundation and portable toolkit
**Result:** Complete. Both workers independently pass the unchanged reference suite
(1,032 module + 19 integration = 1,051 checks, zero failures) and the current
hardware acceptance suite. Nothing was committed, pushed, tagged or published.

## 1. What changed

| Area | Files |
| --- | --- |
| Version source | `VERSION` (`1.0.0`), `assetlab/__init__.py`, `assetlab/version.py` |
| Path/output support | `assetlab/paths.py`; migrated defaults in `tests/references/_helpers.py`, `tests/run_reference_suite.py`, `tests/integration_scene.py`, `references/{export,validation,rendering}.py`, `references/README.md` |
| Remote runner | `assetlab/remote.py`, `scripts/remote_test_runner.py`, `config/workers.example.json` |
| Runner tests | `tests/test_remote_runner.py`, `tests/remote_job_probe.py` |
| Acceptance | `tests/blender_acceptance.py` (current, MANIFOLD); `-v1`, `-v2`, `station_stress.py`, `boolean_diagnostic.py` labeled legacy |
| Metadata/docs | `README.md`, `CHANGELOG.md`, `.gitignore`, `documentation/{SETUP,TESTING,REMOTE_EXECUTION,RELEASE,LIMITATIONS,LEGACY_TESTS,IMPORT_INVENTORY}.md`, `progress.md` |
| Instructions | `AGENTS.md` title/paths updated to BlenderAssetLab; safety/validation rules retained |

No modeling algorithm changed. The 15 reference tests and 12 modeling reference
modules are byte-identical to the pre-edit inventory; only path/output defaults
and legacy labels changed in the remaining reference and test infrastructure.
The pre-edit SHA-256 inventory of all 39 imported files is recorded in
`documentation/IMPORT_INVENTORY.md`.

Behavioral fixes made during migration were limited to portability:

- Replaced required `~/SpaceAssetLab` and host-specific output paths with
  repository-relative defaults plus `BAL_OUTPUT_DIR` / `--output-dir`.
- Fixed the remote runner's parsing of OpenSSH warning output, added the
  `assetlab/` package to the staged snapshot, and exported `BLENDER` /
  `BAL_OUTPUT_DIR` before the `timeout` wrapper so the acceptance command
  expands correctly.

## 2. Environment

- Laptop checkout: `/home/smithkt/git/BlenderAssetLab`
- Workers: `smithkt@192.168.10.26` (FluxBox), `smithkt@192.168.10.23` (StoryAI)
- Blender on both workers: `$HOME/.local/bin/blender`, **Blender 4.5.17 LTS**
- Laptop Blender is 5.2.1, so no local Blender run is used as evidence.
- CPU-only; no installation, sudo, Docker, daemon or new network service.

## 3. Actual commands and results

### 3.1 Runner unit tests (laptop)

```bash
timeout --kill-after=5s 60s python3 -m unittest discover \
  -s tests -p 'test_remote_runner.py' -v
```

Result: **13 tests, OK, exit 0** (0.223 s). Log: `output/local_unit_tests.log`.

### 3.2 Full reference suite, staged snapshot, per worker

```bash
python3 scripts/remote_test_runner.py --worker fluxbox --job suite --output-dir output/remote
python3 scripts/remote_test_runner.py --worker storyai --job suite --output-dir output/remote
```

| Worker | Runner exit | Suite result | Module asserts | Integration asserts | Total | Failures | Blender | Duration |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |
| FluxBox | 0 | PASS | 1,032 | 19 | **1,051** | 0 | 4.5.17 LTS | 48.8 s |
| StoryAI | 0 | PASS | 1,032 | 19 | **1,051** | 0 | 4.5.17 LTS | 35.6 s |

16/16 groups passed on each worker (15 module groups + integration). Per-module
assertion counts (FluxBox): primitives 43, mesh_creation 41, transformations 42,
beveled_geometry 34, extrusion 60, boolean_operations 49, curves 57, modifiers
77, geometry_nodes 38, materials 114, camera_lighting 90, rendering 71,
uv_mapping 80, validation 140, export 96; integration 19.

### 3.3 Current hardware acceptance, isolated output, per worker

```bash
python3 scripts/remote_test_runner.py --worker fluxbox --job acceptance --output-dir output/remote
python3 scripts/remote_test_runner.py --worker storyai --job acceptance --output-dir output/remote
```

| Worker | Runner exit | Checks | Failures | Blender | Threads | Duration |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| FluxBox | 0 | 7/7 | 0 | 4.5.17 LTS | 32 | 3.903 s |
| StoryAI | 0 | 7/7 | 0 | 4.5.17 LTS | 32 | 2.882 s |

Checks passed on both: Geometry Creation, Boolean Operations (MANIFOLD), Material
Assignment, FBX Export, GLB Export, Blender Project Save, Cycles CPU Render.

### 3.4 Runner failure and isolation tests

```bash
# Controlled failing command -> exit code 7 propagated
python3 scripts/remote_test_runner.py --worker fluxbox --job command \
  --command "python3 tests/remote_job_probe.py --label failure_propagation_final --exit-code 7"
# -> runner exit 7, manifest status FAIL

# Second, distinct job on the other worker
python3 scripts/remote_test_runner.py --worker storyai --job command \
  --command "python3 tests/remote_job_probe.py --label distinct_job_final --exit-code 0"
# -> runner exit 0, manifest status PASS

# Invalid worker / missing config -> exit 2
python3 scripts/remote_test_runner.py --worker no-such-worker --job suite
python3 scripts/remote_test_runner.py --config /tmp/opencode/does-not-exist.json --worker fluxbox --job suite

# Unavailable host -> nonzero (SSH 255), ERROR manifest, no partial success
python3 scripts/remote_test_runner.py --config /tmp/opencode/bal-unavailable.json \
  --worker unreachable --job command --command "true"
# -> runner exit 255, manifest status ERROR
```

Both command jobs ran in separate remote workspaces and separate local
directories, and each wrote its own marker into its isolated `BAL_OUTPUT_DIR`
(`output/command_probe/<label>.json`). This confirms distinct job directories and
result collection. Logs: `output/local_runner_negative_tests.log`.

### 3.5 Source snapshot digest

Staged allowlist for every run: `VERSION`, `assetlab/`, `references/`, `tests/`
(46 files). The deterministic SHA-256 tree digest for the final code was
independently recomputed and matches every final manifest:

```text
39b129fbd3e40a6ca09aee42c6c3dedeaa84c44a70fa8bcbceacbbd5441f6b61
```

Each `run_manifest.json` records the digest, file count, requested/resolved
Blender, actual Blender version, remote workspace, timeouts, exit code, timings
and log paths. The runner never uses an existing SpaceAssetLab checkout and never
performs broad remote cleanup; each run gets a unique workspace under
`~/.cache/blenderassetlab/runs/<run-id>/`.

## 4. Evidence paths (ignored output directory)

| Evidence | Path |
| --- | --- |
| FluxBox suite (final) | `output/remote/20261204T120846Z-1ac4884a/` |
| StoryAI suite (final) | `output/remote/20261204T120937Z-a47dbdfe/` |
| FluxBox acceptance (final) | `output/remote/20261204T121015Z-6d063c39/` |
| StoryAI acceptance (final) | `output/remote/20261204T121026Z-2a8c5880/` |
| FluxBox failure propagation | `output/remote/20261204T121038Z-fde9083b/` |
| StoryAI distinct job | `output/remote/20261204T121045Z-ff4c9670/` |
| Unavailable host (ERROR) | `output/remote/20261204T121045Z-b0cdd6d9/` |
| Unit-test log | `output/local_unit_tests.log` |
| Negative-test log | `output/local_runner_negative_tests.log` |

Each run directory contains `run_manifest.json`, `logs/` and the retrieved
`output/` (suite report, per-module JSON, logs, integration artifacts, or
acceptance report plus `.blend`/`.fbx`/`.glb`/`.png`). The suite report is at
`output/remote/<run>/output/reference_suite/suite_report.json`; the acceptance
report at `output/remote/<run>/output/acceptance/acceptance_report.json`.

## 5. Repository and secret inspection

- `git status`: no commits exist (unborn `main`); all deliverables are untracked
  source. No staged files (`git diff --cached` empty).
- Ignored: `config/workers.json`, `output/`, and `__pycache__/`. Generated
  assets, reports, logs, renders, `.blend`/`.fbx`/`.glb`/`.png` and caches are
  excluded by `.gitignore`; test source and the tracked probe fixture remain
  visible.
- Secret scan across source (`PRIVATE KEY`, `password`, `api_key`, `secret`)
  found no matches. The example config contains only non-secret host/user/Blender
  fields; the local `config/workers.json` is ignored.
- No developer-specific absolute path is required by source; the only
  `/home/...` strings are synthetic test fixtures (`/home/tester`).
- No local or remote test processes remained after the runs.

## 6. Legacy scripts and diagnostics

- `tests/blender_acceptance.py` is the current acceptance suite and uses the
  MANIFOLD solver.
- `tests/blender_acceptance-v1.py`, `tests/blender_acceptance-v2.py`,
  `tests/station_stress.py` and `tests/boolean_diagnostic.py` are labeled LEGACY
  in their module docstrings and documented in `documentation/LEGACY_TESTS.md`.
  They were preserved, not removed, and were **not** run.
- `station_stress.py` is intentionally not run: it is resource-heavy (millions of
  faces and a 4K render) and is not part of BAL-001 acceptance.

## 7. Verified vs. not verified

- **Verified by execution:** runner unit tests; full 1,051-check suite on both
  workers; current acceptance on both workers; failure propagation (exit 7),
  distinct job directories/results, invalid-config handling (exit 2) and
  unavailable-host handling (exit 255); final snapshot digest reproducibility;
  no orphaned processes.
- **Verified by inspection:** `.gitignore` coverage, Git status/staged state,
  secret/path scans, legacy labels, MANIFOLD-only policy, pre/post source hashes.
- **Not verified:** local Blender execution (laptop has 5.2.1, not 4.5.17);
  legacy scripts and stress diagnostics (not run); Unreal Engine import (unit
  scale 1 m = 100 cm is documented only, not tested in Unreal); no publication or
  deployment.

## 8. Remaining risks and limitations

- Remote execution requires pre-existing noninteractive SSH and `rsync`; the
  runner manages no credentials or services.
- Remote workspaces are intentionally retained for inspection; cleanup is manual
  and must target a specific run directory. No broad cleanup is performed.
- The staged snapshot excludes `README.md`, `CHANGELOG.md`, `documentation/` and
  `config/`; this is intentional so only executable source and tests are
  transferred. It includes `assetlab/` because the suite imports it.
- No license has been selected; distribution requires owner approval.
- BLENDER on the workers is selected explicitly per config; the runner records the
  actual version rather than assuming it.

## 9. Boundaries honored

No commit, push, tag, release, GitHub change, installation, sudo, daemon or
worker service. No original SpaceAssetLab files or shared storage were modified.
The only remote cleanup was removal of the temporary `/tmp/bal001-baseline`
staging artifact created during this task; per-run workspaces were left intact.
# BAL-003 Production Correction — 2026-12-05

## Prod3 final execution corrections

`bal003-prod3` is implemented, tested and packaged but not installed. Trusted
jobs now select the executed sandbox runner rather than its bind destination;
artifact errors preserve execution identity and distinguish symlink, hardlink,
FIFO and transport failures. Job responses include bounded cgroup counters,
and acceptance requires exact 1,051/1,051 and 7/7 reports, SIGXCPU, OOM-kill and
PID-limit events, and empty descendant cgroups after timeout/cancellation.

- Local automated result: 101/101 PASS.
- FluxBox and StoryAI isolated toolkit regressions: 1,051/1,051 and 7/7 each.
- FluxBox corrected trusted-runner component: exit 0, 7/7, five artifacts.
- FluxBox descriptor component: fds 0-3 enumerable, zero reopenable.
- Final archive: `7807ae2e8598f499a2dfc272de25385def658d89d59824c0fe9183eb7ad88179`.
- Final inventory: `0ef87c4e07530301f76ded85dc973fdc17b2e90f47675e33ecf62119fef7d8a3`.
- Production acceptance is not claimed; owner deployment and the complete
  installed-service procedure remain outstanding.

The `bal003-prod2` implementation, regressions, immutable snapshot, deployment
commands and rollback procedure are complete. Production installation was not
modified; BAL-003 remains incomplete until owner deployment and full service
acceptance on FluxBox and StoryAI.

- Root cause A: Bubblewrap 0.6.1 rejects prod1's unsupported `--size` option.
  The worker never requested a cgroup namespace, and the corrected full probe
  passes on FluxBox under transient systemd `RestrictNamespaces=~cgroup`.
- Root cause B: the API PID occupied the delegated root while
  `cgroup.subtree_control` was empty. Prod2 moves it to `api`, enables
  `memory pids`, and validates real child limit writes and kill support.
- Defects C/D: the acceptance client now parses `releases`/`jobs` envelopes,
  gates execution on readiness, records blocked tests, requires execution-phase
  evidence and always finalizes handled failures plus toolkit integrity checks.
- Local automated tests: 96/96 PASS in 7.445 s.
- FluxBox and StoryAI protected regressions: 1,051/1,051 reference assertions
  and 7/7 hardware checks on each, with zero failures.
- Snapshot: 18 files; archive SHA-256
  `8034b0c5c8676782542aaadd2617375e1894f9a25d7598cb2b03affc680e5f82`;
  inventory SHA-256
  `9b70512d2168e4feacc809ffbd3e7155f23233b04a066667af44f80a19956414`.
- Production acceptance is not claimed. StoryAI still lacks the worker service,
  and FluxBox still runs `bal003-prod1` pending owner action.
