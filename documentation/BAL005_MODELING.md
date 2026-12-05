# BAL-005 / BAL-006 Modeling API

The high-level toolkit lives under `assetlab.modeling`. All dimensions and
coordinates are meters in Blender's right-handed, Z-up space. Functions reject
non-finite or non-positive dimensions before creating geometry.

## Coordinate and result conventions

- Segment builders accept world-space `start` and `end` points. Their local +Z
  axis spans the segment; `up_hint` chooses roll.
- Surface placement uses local +Z for the supplied normal and local +Y as close
  as possible to `up_hint`.
- Single-part builders return `bpy.types.Object`. Compound builders return
  `_core.Assembly` with `objects`, named `parts`, world-space `attachments` and
  JSON-friendly `metadata`.
- Individual solid parts are outward-wound, finite and manifold. Deliberately
  editable curve hoses are documented; request `as_mesh=True` for a watertight
  export mesh.
- Booleans use only the MANIFOLD solver and validate operands and results.

## Modules

| Import | Primary public functions |
| --- | --- |
| `structural_components` | `rectangular_beam`, `round_beam`, `rectangular_hollow_section`, `round_hollow_section`, `profile_beam`, `gusset`, `mounting_bracket`, `rectangular_frame`, `truss`, `platform` |
| `armor_panels` | `polygonal_panel`, `beveled_plate`, `layered_armor`, `add_cutouts`, `recessed_panel`, `segmented_plating`, `mounting_points` |
| `mechanical_components` | `shaft`, `shaft_collar`, `bushing`, `bearing_housing`, `pin_joint`, `hinge`, `flange`, `coupling`, `spur_gear`, `sprocket` |
| `surface_detailing` | `bolt`, `nut`, `washer`, `rivet`, `fastener_pattern`, `slotted_vent`, `louvers`, `grille`, `recessed_seam`, `ribs`, `recessed_access_detail` |
| `surface_placement` | `local_frame`, `place_on_point`, `align_along_segment`, `linear_pattern`, `grid_pattern`, `radial_pattern`, `raycast_surface`, `place_by_raycast` |
| `hydraulic_systems` | `hydraulic_cylinder_between`, `cylinder_barrel`, `piston_rod`, `end_caps`, `clevis_mount`, `hydraulic_hose`, `hose_fitting` |
| `industrial_materials` | `painted_steel`, `bare_metal`, `worn_metal`, `rubber`, `industrial_glass`, `emissive_indicator`, `standard_palette` |
| `cooling_systems` | `radiator_core`, `fan`, `heat_exchanger`, `rectangular_duct`, `vent_assembly` |
| `power_systems` | `equipment_mount`, `motor`, `generator`, `power_unit` |
| `access_systems` | `hinged_door`, `hatch`, `ladder`, `handrail`, `walkway`, `removable_access_panel` |
| `asset_finishing` | `normal_report`, `evaluated_mesh_report`, `cleanup_object`, `assign_material`, `combined_bounds`, `finish_asset` |
| `asset_pipeline` | `deterministic_name`, `organize_collection`, `setup_preview`, `export_asset` |
| `tracks_and_wheels` | `tire`, `road_wheel`, `idler_wheel`, `track_roller`, `drive_sprocket`, `capsule_track_path`, `track_links`, `continuous_track_loop`, `suspension_mount` |
| `articulated_assemblies` | `pivot_joint`, `boom_segment`, `multi_segment_boom`, `linkage`, `articulated_arm` |
| `hull_geometry` | `validate_section`, `cross_section`, `section_loft`, `tapered_body`, `curved_body`, `shell_loft` |
| `cabling_systems` | `validate_route`, `endpoint_connector`, `routed_cable`, `conduit`, `cable_bundle`, `cable_clamp` |
| `modular_connections` | `attachment_frame`, `transformed_frame`, `mating_transform`, `mate_object`, `bolt_pattern_points`, `attachment_socket`, `mounting_plate`, `flanged_connection` |
| `architectural_components` | `modular_wall`, `floor_slab`, `column`, `staircase`, `architectural_platform`, `railing` |
| `containers_and_tanks` | `crate`, `cargo_container`, `cylindrical_tank`, `mounting_saddles`, `access_port` |
| `tooling_components` | `mounting_interface`, `excavator_bucket`, `gripper`, `claw`, `auger` |

Use Python `help(function)` or inspect the source for complete signatures and
defaults. Public APIs have docstrings, but BAL-005 is not fully type annotated;
annotations were added where compatible and full annotation coverage was not
independently verified.

Representative entry-point signatures (defaults are in meters unless noted):

```python
rectangular_beam(name, start, end, width=0.1, depth=0.1,
                 up_hint=(0, 0, 1), material=None)
polygonal_panel(name, outline, thickness, location=(0, 0, 0),
                normal=(0, 0, 1), up_hint=(0, 1, 0), material=None)
spur_gear(name, center=(0, 0, 0), axis=(0, 0, 1), teeth=20,
          module=0.02, thickness=0.06, pressure_angle_degrees=20,
          bore_radius=0.04, material=None)
fastener_pattern(name, points, kind="BOLT", origin=(0, 0, 0),
                 normal=(0, 0, 1), up_hint=(0, 1, 0), **kwargs)
place_by_raycast(obj, origin, direction, max_distance=1.0,
                 up_hint=(0, 1, 0), offset=0.0, on_miss="RETURN_NONE")
hydraulic_cylinder_between(name, base_mount, rod_mount, barrel_length, stroke,
                           barrel_radius=.12, rod_radius=.045,
                           min_engagement=.16, cap_width=.025,
                           pin_radius=.035, material=None, rod_material=None)
painted_steel(name="PaintedSteel", color=(.18, .28, .38, 1), roughness=.34,
              metallic=.05, variation=0.0)
radiator_core(name, size=(1.0, .7, .12), fin_count=18, tube_count=6,
              frame_width=.035, material=None, fin_material=None)
power_unit(name, origin=(0, 0, 0), motor_length=.7, motor_radius=.28,
           include_generator=False, material=None)
walkway(name, origin=(0, 0, 0), size=(2.4, .8), deck_thickness=.045,
        frame_depth=.14, rail_height=.9, both_sides=True, material=None)
cleanup_object(obj, merge_distance=1e-5, recalculate_normals=True,
               remove_loose=True, in_place=False, require_closed=True)
export_asset(objects, output_dir, asset_name, variant="default", preview=True,
             resolution=(256, 192), samples=8, threads=2,
             apply_modifiers=False)

# BAL-006 additions
continuous_track_loop(name, wheel_centers, wheel_radius, axis=(0, 1, 0),
                      pitch=.11, width=.18, thickness=.035, arc_segments=24,
                      material=None)
multi_segment_boom(name, base, lengths, angles_degrees, joint_axis=(0, 1, 0),
                   initial_direction=(1, 0, 0), limits_degrees=None,
                   width=.18, depth=.12, end_radius=.10, pin_radius=.035,
                   material=None)
section_loft(name, sections, cap_ends=True, material=None)
routed_cable(name, points, radius=.012, minimum_bend_radius=.05,
             resolution=2, as_mesh=True, connectors=True,
             material=None, connector_material=None)
mating_transform(source_local, target_world, offset=0.0, twist_degrees=0.0)
staircase(name, origin=(0, 0, 0), direction=(0, 1, 0), up=(0, 0, 1),
          width=1.0, total_rise=1.8, steps=10, run=.28, material=None)
cylindrical_tank(name, center=(0, 0, 0), axis=(1, 0, 0), radius=.6,
                 straight_length=2.0, end_geometry="ROUNDED", head_depth=.25,
                 reinforcement_count=3, material=None)
excavator_bucket(name, origin=(0, 0, 0), forward=(0, 1, 0), up=(0, 0, 1),
                 width=1.0, depth=.75, height=.65, side_thickness=.035,
                 tooth_count=5, tooth_length=.16, material=None,
                 tooth_material=None)
```

## Examples

```python
from assetlab.modeling import structural_components as structure
from assetlab.modeling import mechanical_components as mechanical

beam = structure.profile_beam(
    "DiagonalI", "I", start=(0, 0, 0), end=(2, 1, 1.5),
    width=0.24, height=0.36, thickness=0.04,
)
gear = mechanical.spur_gear(
    "DriveGear", center=(0, 0, 1), axis=(0, 1, 1),
    teeth=24, module=0.018, thickness=0.065, bore_radius=0.045,
)
```

```python
from assetlab.modeling import armor_panels, hydraulic_systems

panel = armor_panels.polygonal_panel(
    "Guard", [(-1, -.6), (1, -.6), (1.2, .2), (.7, .8), (-1, .7)],
    thickness=.06, location=(0, 0, 1), normal=(0, -1, .2),
)
armor_panels.add_cutouts(panel, [
    {"shape": "CIRCLE", "center": (-.45, 0), "radius": .12},
    {"shape": "RECTANGLE", "center": (.4, 0), "size": (.25, .4)},
])

actuator = hydraulic_systems.hydraulic_cylinder_between(
    "Lift", base_mount=(0, 0, 0), rod_mount=(1.8, 0, 1.1),
    barrel_length=1.6, stroke=.8, min_engagement=.22,
)
```

```python
import os
from pathlib import Path
from assetlab.modeling import asset_pipeline

report = asset_pipeline.export_asset(
    objects=actuator.objects,
    output_dir=Path(os.environ["BAL_OUTPUT_DIR"]) / "my_asset",
    asset_name="Lift Actuator",
    variant="long stroke",
    preview=True,
    resolution=(256, 192),
    samples=8,
    threads=2,
)
assert report["status"] == "PASS"
```

## Validation and cleanup

`asset_finishing.cleanup_object` works on a duplicate unless `in_place=True` is
explicit. It measures before/after counts and raises `FinishingError` with the
candidate and report when the result remains invalid. `asset_pipeline` refuses
failed closed-solid validation before writing exports.

`raycast_surface` returns a `SurfaceHit(hit=False)` record on a miss.
`place_by_raycast(..., on_miss="RAISE")` raises `LookupError`; it never silently
places at the ray origin or world origin.

## Known limitations

- Spur gears, sprockets, fastener threads, motors, generators and hydraulic
  parts are visually/mechanically useful layout geometry, not certified
  manufacturing, pressure, strength or contact designs.
- Procedural noise/bump materials require texture baking for faithful FBX/GLB
  export. Scalar Principled values and material assignments are reimport-tested.
- GLB and FBX are reimported in Blender. Unreal Engine compatibility is not
  independently tested. Internal meters correspond to 100 Unreal centimeters.
- Panel outlines must be simple polygons; self-intersection is not inferred or
  repaired.
- Track paths currently support planar closed polylines. The convenience
  capsule loop supports ordered collinear equal-radius wheels; actual link
  pitch is adjusted slightly and reported so the loop closes exactly.
- Articulated builders calculate static poses and hierarchy; they do not run
  physics, collision detection or inverse kinematics.
- Hull lofts require the same simple-polygon vertex count at every section.
  Shell thickness is a documented radial vertex inset, not a normal-offset or
  pressure-vessel construction.
- Cable bend validation checks available tangent lengths. Routed conduit is a
  visual outside envelope; its recorded wall thickness does not claim a hollow
  swept solid.
- Modular connection frames use local +Z as the mating normal. Source frames
  passed to `mating_transform` are object-local; target frames are world-space.
- Architectural components are visual/layout geometry without building-code,
  structural-load, egress or accessibility certification.
- Tanks are not pressure rated. Rounded heads are separate editable solids;
  access-port necks have real bores but do not cut the tank wall.
- Buckets, grippers, claws and augers are editable visual layout tools, not
  simulated or engineering-certified ground/contact mechanisms.

## Headless verification

Each group has an independent Blender test under `tests/modeling/`:

```bash
/path/to/blender-4.5.17 --background --factory-startup --python-exit-code 1 \
  --python tests/modeling/test_structural_components.py
```

`tests/modeling/build_industrial_demo.py` builds two distinct combined
configurations and writes editable blend, FBX, GLB, validated preview PNG and
independent validation JSON artifacts below `BAL_OUTPUT_DIR/bal005/demo/`.

`tests/modeling/build_extended_demo.py` builds the BAL-006 tracked articulated
utility machine and writes editable/export/preview/validation artifacts below
`BAL_OUTPUT_DIR/bal006/demo/`.
