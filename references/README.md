# BlenderAssetLab Reference Library

Verified Blender **4.5.17 LTS** building blocks for hard-surface/mechanical
assets. Every module is headless-safe, uses meters, and is covered by an
independent test in `tests/references/`. Boolean code uses only the
**MANIFOLD** solver; `EXACT` must never be used.

## Running a demonstration

```bash
/path/to/blender --background --factory-startup --python-exit-code 1 \
  --python references/<module>.py
```

A demonstration only runs under `if __name__ == "__main__":`; importing a
module has no scene side effects. Demonstration output defaults to
`<repository>/output/demos/` and can be redirected with `BAL_OUTPUT_DIR`.

## Importing into your script

Add the reference directory once, then import the modules you need. Resolve it
relative to your checkout, not a host-specific home path:

```python
import sys
from pathlib import Path

checkout = Path(__file__).resolve().parents[1]  # adjust to your script layout
sys.path.insert(0, str(checkout / "references"))

import primitives
import validation

cube = primitives.create_cube("Hull", size=2.0)
report = validation.validate_mesh(cube, closed_solid=True, max_triangles=1000)
```

Read only the modules relevant to the current task. `references/README.md`
(not every reference file) is the index.

## Module index

| Module | Demonstrates | Key functions |
| --- | --- | --- |
| `primitives.py` | Validated cubes, boxes, cylinders, cones, spheres, torus, plane | `create_cube`, `create_box`, `create_cylinder`, `create_cone`, `create_uv_sphere`, `create_icosphere`, `create_torus`, `create_plane` |
| `mesh_creation.py` | Direct mesh creation, bmesh, normals, merge/cleanup | `mesh_from_pydata`, `create_mesh_object`, `create_box_pydata`, `create_tetrahedron`, `create_bmesh_box`, `recalculate_normals`, `flip_normals`, `merge_by_distance`, `cleanup_mesh` |
| `transformations.py` | Relative/absolute transforms, origins, parenting, bounds, alignment | `translate_object`, `rotate_object`, `scale_object`, `apply_transforms`, `set_origin`, `parent_objects`, `world_bounds`, `align_object_to_vector` |
| `beveled_geometry.py` | Bevel modifier, applied bevels, angle-limited smoothing | `add_bevel_modifier`, `apply_bevel`, `create_beveled_box`, `bevel_custom_mesh`, `shade_smooth_by_angle`, `count_sharp_edges` |
| `extrusion.py` | Profile validation, prisms, tapers, lofts, hollow sections | `validate_profile`, `extrude_profile`, `tapered_extrusion`, `loft_cross_sections`, `hollow_section`, `extrude_face`, `inset_face`, `cap_boundary` |
| `boolean_operations.py` | MANIFOLD-only difference/union/intersection with validation | `inspect_solid`, `require_solid`, `boolean_difference`, `boolean_union`, `boolean_intersection`, `remove_cutter` |
| `curves.py` | Bezier/poly curves, pipes, cables, custom bevel profiles, mesh conversion | `create_poly_curve`, `create_bezier_curve`, `create_profile_curve`, `set_bevel_object`, `create_pipe`, `create_cable`, `curve_to_mesh` |
| `modifiers.py` | Array, mirror, solidify, bevel, subdivision, decimate, stack inspection | `add_array_modifier`, `add_mirror_modifier`, `add_solidify_modifier`, `add_bevel_modifier`, `add_subsurf_modifier`, `apply_modifier`, `modifier_stack` |
| `geometry_nodes.py` | Instance scattering group and modifier inputs | `create_instance_scatter_group`, `set_modifier_input`, `add_geometry_nodes_modifier`, `evaluated_geometry_info` |
| `materials.py` | Principled metal/dielectric/glass/emissive/transparent materials, slots | `create_principled_material`, `create_metal_material`, `create_dielectric_material`, `create_glass_material`, `create_emissive_material`, `create_transparent_material`, `assign_material`, `assign_faces_to_slot` |
| `camera_lighting.py` | Aimed cameras, automatic framing, area/point/sun lights, world, studio rig | `create_camera`, `look_at`, `frame_objects`, `set_scene_camera`, `world_space_bounds`, `create_area_light`, `create_point_light`, `create_sun_light`, `configure_world`, `create_studio_lighting` |
| `rendering.py` | CPU Cycles setup and programmatic render validation | `configure_cycles`, `configure_png_output`, `image_statistics`, `validate_render`, `render_scene`, `save_uniform_test_image` |
| `uv_mapping.py` | UV layers, explicit UVs, planar/cylindrical projection, Smart UV Project | `create_uv_layer`, `set_uv_coordinates`, `planar_project`, `cylindrical_project`, `auto_unwrap`, `uv_report`, `validate_uvs` |
| `validation.py` | Counts, bounds, topology, signed volume, materials, UVs, budgets, JSON reports | `mesh_statistics`, `validate_mesh`, `validate_objects`, `mesh_counts`, `evaluated_triangle_count`, `mesh_bounds`, `topology_report`, `signed_volume`, `material_report`, `uv_layer_report`, `write_report` |
| `export.py` | Editable blend, FBX/GLB export, reimport and geometry comparison | `save_blend`, `blend_report`, `export_fbx`, `export_glb`, `import_asset`, `mesh_snapshot`, `verify_reimport`, `meters_to_unreal_centimeters` |

## Required parameters and outputs

Most creators take a `name`, metric dimensions/radius/depth and a `location`.
Invalid input raises `ValueError` (wrong type raises `TypeError`) before the
scene is modified.

| Function | Required | Returns / output |
| --- | --- | --- |
| `create_cube(name, size)` | `size > 0` | mesh object, selected/active |
| `create_box(name, dimensions)` | three positive dimensions | mesh object |
| `create_cylinder(name, radius, depth, vertices)` | positive radius/depth, `vertices >= 3` | capped mesh object |
| `create_uv_sphere(name, radius, segments, ring_count)` | positive radius, sufficient segments/rings | mesh object |
| `create_beveled_box(name, dimensions, bevel_width)` | positive dimensions/width | beveled mesh object |
| `extrude_profile(name, profile, depth)` | >= 3 finite points, positive depth | closed prism |
| `hollow_section(name, outer_profile, inner_profile, depth)` | equal point counts, inner area < outer area | closed ring solid |
| `boolean_difference(target, cutter)` | two closed solids | modified `target`, cutters validated first |
| `create_pipe(name, points, radius)` | >= 2 finite points, positive radius | curve object |
| `curve_to_mesh(curve_obj)` | curve object | watertight mesh (merged welds, recalculated normals) |
| `create_metal_material(name, base_color, roughness)` | valid RGBA color, roughness 0–1 | material |
| `create_emissive_material(name, color, strength)` | valid RGBA color, strength > 0 | material |
| `create_camera(name, lens, ...)` | positive lens, valid clip range | camera object |
| `frame_objects(camera, objects, margin)` | mesh objects, `margin >= 1` | camera positioned to include all bounds |
| `render_scene(scene, filepath, samples, resolution, threads)` | PNG path, positive samples/resolution/threads | render report + validated PNG |
| `validate_mesh(obj, ...)` | mesh object | JSON-ready report with checks and statistics |
| `validate_objects(objects, report_path, ...)` | meshes | combined report, optional JSON file |
| `export_fbx(objects, filepath, ...)` | selected meshes, `.fbx` path | export report + snapshot |
| `export_glb(objects, filepath, ...)` | selected meshes, `.glb` path | export report + snapshot |
| `verify_reimport(snapshot, imported_objects)` | source snapshot + imported meshes | comparison report |

## Which reference to use

| Task | Start with |
| --- | --- |
| Basic shape / panel / hull block | `primitives.py` |
| Custom polygon or exact topology | `mesh_creation.py`, `extrusion.py` |
| Hard-surface edge bevels | `beveled_geometry.py` |
| Cut a hatch, port or tunnel | `boolean_operations.py` (MANIFOLD only) |
| Pipes, cables, bent conduits | `curves.py` |
| Repeated ribs, symmetry, shells, smoothing | `modifiers.py` |
| Scattered bolts or repeated details | `geometry_nodes.py` |
| Metal / glass / emissive finishes | `materials.py` |
| Presentation camera and lights | `camera_lighting.py` |
| Preview image | `rendering.py` |
| UVs for texturing | `uv_mapping.py` |
| Prove geometry is valid before export | `validation.py` |
| Blend/FBX/GLB deliverables | `export.py` |

## Combining references

A small mechanical assembly:

```python
import beveled_geometry, boolean_operations, curves, materials, primitives

hull = beveled_geometry.create_beveled_box("Hull", (4, 2.5, 1.8), bevel_width=0.08, segments=3)
hatch = primitives.create_cylinder("HatchCutter", radius=0.45, depth=1.0, vertices=32,
                                   location=(0.8, 0, 1.0))
boolean_operations.boolean_difference(hull, hatch)
boolean_operations.remove_cutter(hatch)

pipe_curve = curves.create_cable("CoolantPipe", points=[(-1.8, 0, 1.2), (-0.6, 0.5, 1.8),
                                                        (0.6, 0.5, 1.8), (1.8, 0, 1.2)],
                                 radius=0.09)
pipe = curves.curve_to_mesh(pipe_curve)
materials.assign_material(hull, materials.create_metal_material("HullMetal",
                                                              (0.35, 0.38, 0.42, 1), 0.35))
materials.assign_material(pipe, materials.create_dielectric_material("PipePaint",
                                                                    (0.8, 0.4, 0.2, 1), 0.4))
```

Validate closed solids before exporting:

```python
import validation
report = validation.validate_objects([hull, pipe], closed_solid=True,
                                     report_path="reports/assembly_validation.json")
assert report["status"] == "PASS"
```

## Units, orientation and export

- Internal units are **meters**; Blender is Z-up, right-handed.
- Render with **CPU Cycles only**. `configure_cycles` sets `device='CPU'`,
  `threads_mode='FIXED'` and explicit thread count.
- Export FBX with `FBX_SCALE_ALL`, `global_scale=1.0`, forward `-Z`, up `Y`.
- Export GLB with `export_yup=True` (glTF standard).
- Unreal Engine consumes **centimeters**: 1 m = 100 cm. Use
  `meters_to_unreal_centimeters`. Unreal import compatibility is documented,
  not independently verified here.
- Closed solids must have positive signed volume. `validation.py` checks the
  signed value; never use `abs(volume)` to hide inverted winding.

## Known limitations

- `mesh_from_pydata` validates indices/finiteness but does not detect
  self-intersection; provide sensible topology.
- Icosphere bounds are not axis-aligned; measure vertex radius, not
  `object.dimensions`.
- Blender 4.5: bevel modifier uses `use_clamp_overlap`; `Curve.bevel_profile`
  is read-only, so use `set_bevel_object`.
- Planar/cylindrical UV projection does not split the wrap seam; use
  `auto_unwrap` (Smart UV Project) for closed curved meshes.
- FBX preserves quads; GLB triangulates. Compare triangle counts and world
  bounds, not raw vertex counts, after reimport.
- Render validation detects blank, uniform and fully transparent images; it
  cannot judge artistic quality.
- Boolean operations require closed manifold operands and use MANIFOLD only.

## Tests

```bash
python3 tests/run_reference_suite.py --blender /path/to/blender-4.5.17
```

The runner executes every `tests/references/test_*.py`, records timings and
JSON reports under `output/reference_suite/`, then runs the integration scene.
A nonzero exit status means at least one required test failed.
