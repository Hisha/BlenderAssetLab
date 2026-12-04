"""Independent Blender tests for references/materials.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bpy
import materials
import primitives


def principled(material):
    return next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")


def test(checker):
    # Principled BSDF ------------------------------------------------------
    material = materials.create_principled_material(
        "TestPrincipled",
        base_color=(0.2, 0.4, 0.6),
        metallic=0.25,
        roughness=0.35,
        ior=1.5,
        alpha=0.9,
    )
    node = principled(material)
    checker.check("material_uses_nodes", material.use_nodes, measured=material.use_nodes, expected=True)
    checker.equal("principled_node_type", node.type, "BSDF_PRINCIPLED")
    checker.close("base_color_r", node.inputs["Base Color"].default_value[0], 0.2)
    checker.close("base_color_g", node.inputs["Base Color"].default_value[1], 0.4)
    checker.close("base_color_b", node.inputs["Base Color"].default_value[2], 0.6)
    checker.close("base_color_a", node.inputs["Base Color"].default_value[3], 1.0)
    checker.close("metallic", node.inputs["Metallic"].default_value, 0.25)
    checker.close("roughness", node.inputs["Roughness"].default_value, 0.35)
    checker.close("ior", node.inputs["IOR"].default_value, 1.5)
    checker.close("alpha", node.inputs["Alpha"].default_value, 0.9)
    checker.close("transmission_default", node.inputs["Transmission Weight"].default_value, 0.0)
    checker.check("has_transmission_weight", "Transmission Weight" in node.inputs, measured=list(node.inputs.keys()), expected="Transmission Weight")
    checker.check("has_emission_color", "Emission Color" in node.inputs, measured=list(node.inputs.keys()), expected="Emission Color")
    checker.check("has_emission_strength", "Emission Strength" in node.inputs, measured=list(node.inputs.keys()), expected="Emission Strength")
    checker.check("has_specular_ior_level", "Specular IOR Level" in node.inputs, measured=list(node.inputs.keys()), expected="Specular IOR Level")
    checker.check("no_legacy_specular", "Specular" not in node.inputs, measured=list(node.inputs.keys()), expected="no 'Specular'")
    checker.check("no_legacy_transmission", "Transmission" not in node.inputs, measured=list(node.inputs.keys()), expected="no 'Transmission'")
    output = next(item for item in material.node_tree.nodes if item.type == "OUTPUT_MATERIAL")
    checker.check(
        "principled_connected_to_output",
        any(link.from_socket == node.outputs["BSDF"] and link.to_socket == output.inputs["Surface"] for link in material.node_tree.links),
        measured=len(material.node_tree.links),
        expected="BSDF -> Surface",
    )

    # Metallic and dielectric ----------------------------------------------
    metal = materials.create_metal_material("TestMetal", roughness=0.15)
    metal_node = principled(metal)
    checker.close("metal_metallic", metal_node.inputs["Metallic"].default_value, 1.0)
    checker.close("metal_roughness", metal_node.inputs["Roughness"].default_value, 0.15)
    dielectric = materials.create_dielectric_material("TestDielectric", roughness=0.7, ior=1.33)
    dielectric_node = principled(dielectric)
    checker.close("dielectric_metallic", dielectric_node.inputs["Metallic"].default_value, 0.0)
    checker.close("dielectric_roughness", dielectric_node.inputs["Roughness"].default_value, 0.7)
    checker.close("dielectric_ior", dielectric_node.inputs["IOR"].default_value, 1.33)

    # Glass and transparency ----------------------------------------------
    glass = materials.create_glass_material("TestGlass", roughness=0.01, ior=1.5)
    glass_node = principled(glass)
    checker.close("glass_transmission", glass_node.inputs["Transmission Weight"].default_value, 1.0)
    checker.close("glass_roughness", glass_node.inputs["Roughness"].default_value, 0.01)
    checker.close("glass_ior", glass_node.inputs["IOR"].default_value, 1.5)
    checker.equal("glass_blend_method", glass.blend_method, "HASHED")
    checker.equal("glass_surface_render_method", glass.surface_render_method, "DITHERED")

    transparent = materials.create_transparent_material("TestTransparent", color=(1.0, 0.5, 0.25, 0.3))
    transparent_node = principled(transparent)
    checker.close("transparent_alpha", transparent_node.inputs["Alpha"].default_value, 0.3)
    checker.close("transparent_base_r", transparent_node.inputs["Base Color"].default_value[0], 1.0)
    checker.close("transparent_base_g", transparent_node.inputs["Base Color"].default_value[1], 0.5)
    checker.close("transparent_base_b", transparent_node.inputs["Base Color"].default_value[2], 0.25)
    checker.equal("transparent_blend_method", transparent.blend_method, "BLEND")
    checker.equal("transparent_surface_render_method", transparent.surface_render_method, "BLENDED")
    checker.check("transparent_backface_culling", transparent.use_backface_culling, measured=transparent.use_backface_culling, expected=True)

    # Emission -------------------------------------------------------------
    emissive = materials.create_emissive_material("TestEmissive", color=(1.0, 0.2, 0.05), strength=4.5)
    emissive_node = principled(emissive)
    checker.close("emissive_strength", emissive_node.inputs["Emission Strength"].default_value, 4.5)
    checker.close("emissive_color_r", emissive_node.inputs["Emission Color"].default_value[0], 1.0)
    checker.close("emissive_color_g", emissive_node.inputs["Emission Color"].default_value[1], 0.2)
    checker.close("emissive_color_b", emissive_node.inputs["Emission Color"].default_value[2], 0.05)

    # Procedural noise -----------------------------------------------------
    noisy = materials.create_principled_material("TestNoise", roughness=0.5)
    nodes = materials.add_noise_texture(
        noisy,
        scale=7.0,
        detail=3.0,
        roughness=0.6,
        color_a=(0.0, 0.0, 0.0, 1.0),
        color_b=(1.0, 1.0, 1.0, 1.0),
        bump_strength=0.3,
        bump_distance=0.01,
    )
    checker.equal("noise_node_type", nodes["noise"].type, "TEX_NOISE")
    checker.equal("ramp_node_type", nodes["ramp"].type, "VALTORGB")
    checker.equal("bump_node_type", nodes["bump"].type, "BUMP")
    checker.close("noise_scale", nodes["noise"].inputs["Scale"].default_value, 7.0)
    checker.close("noise_detail", nodes["noise"].inputs["Detail"].default_value, 3.0)
    checker.close("noise_roughness", nodes["noise"].inputs["Roughness"].default_value, 0.6)
    checker.close("ramp_low", nodes["ramp"].color_ramp.elements[0].color[0], 0.0)
    checker.close("ramp_high", nodes["ramp"].color_ramp.elements[1].color[0], 1.0)
    checker.close("bump_strength", nodes["bump"].inputs["Strength"].default_value, 0.3)
    checker.close("bump_distance", nodes["bump"].inputs["Distance"].default_value, 0.01)
    noise_node = nodes["noise"]
    ramp_node = nodes["ramp"]
    bump_node = nodes["bump"]
    noise_principle = principled(noisy)
    links = noisy.node_tree.links
    checker.check(
        "noise_to_ramp_link",
        any(link.from_socket == noise_node.outputs["Fac"] and link.to_socket == ramp_node.inputs["Fac"] for link in links),
        measured=len(links),
        expected="Noise Fac -> Ramp Fac",
    )
    checker.check(
        "ramp_to_base_color_link",
        any(link.from_socket == ramp_node.outputs["Color"] and link.to_socket == noise_principle.inputs["Base Color"] for link in links),
        measured=len(links),
        expected="Ramp Color -> Base Color",
    )
    checker.check(
        "noise_to_bump_link",
        any(link.from_socket == noise_node.outputs["Fac"] and link.to_socket == bump_node.inputs["Height"] for link in links),
        measured=len(links),
        expected="Noise Fac -> Bump Height",
    )
    checker.check(
        "bump_to_normal_link",
        any(link.from_socket == bump_node.outputs["Normal"] and link.to_socket == noise_principle.inputs["Normal"] for link in links),
        measured=len(links),
        expected="Bump Normal -> Principled Normal",
    )

    # Material assignment --------------------------------------------------
    cube = primitives.create_cube("MaterialCube", size=1.0)
    index = materials.assign_material(cube, metal)
    checker.equal("assign_first_index", index, 0)
    checker.equal("assign_slot_count", len(cube.material_slots), 1)
    checker.check("assign_slot_material", cube.material_slots[0].material == metal, measured=cube.material_slots[0].material.name, expected=metal.name)
    checker.equal("assign_active_index", cube.active_material_index, 0)
    same_index = materials.assign_material(cube, metal)
    checker.equal("assign_reuses_slot", same_index, 0)
    checker.equal("assign_no_duplicate", len(cube.material_slots), 1)

    dielectric_index = materials.assign_material(cube, dielectric)
    checker.equal("assign_second_index", dielectric_index, 1)
    checker.equal("assign_second_slot_count", len(cube.material_slots), 2)
    checker.equal("assign_second_active", cube.active_material_index, 1)

    replacement = materials.create_dielectric_material("ReplacementMaterial")
    materials.assign_material(cube, replacement, slot_index=0)
    checker.check("assign_replaces_slot", cube.material_slots[0].material == replacement, measured=cube.material_slots[0].material.name, expected=replacement.name)
    checker.equal("assign_replace_slot_count", len(cube.material_slots), 2)

    # Multiple slots and per-face assignment -------------------------------
    multi = primitives.create_uv_sphere("MultiSphere", radius=1.0, segments=12, ring_count=6)
    red = materials.create_dielectric_material("RedSlot", base_color=(1.0, 0.0, 0.0))
    blue = materials.create_metal_material("BlueSlot", base_color=(0.0, 0.0, 1.0))
    indices = materials.add_material_slots(multi, [red, blue])
    checker.equal("multi_slot_indices", indices, [0, 1])
    checker.equal("multi_slot_count", len(multi.material_slots), 2)
    checker.equal("multi_active_first", multi.active_material_index, 0)
    checker.equal("faces_default_slot", sorted({polygon.material_index for polygon in multi.data.polygons}), [0])
    changed = materials.assign_faces_to_slot(multi, 1, range(0, len(multi.data.polygons), 2))
    checker.check("faces_changed", changed > 0, measured=changed, expected="> 0")
    even_faces = [polygon.material_index for index, polygon in enumerate(multi.data.polygons) if index % 2 == 0]
    odd_faces = [polygon.material_index for index, polygon in enumerate(multi.data.polygons) if index % 2 == 1]
    checker.check("even_faces_slot_one", all(value == 1 for value in even_faces), measured=sorted(set(even_faces)), expected=1)
    checker.check("odd_faces_slot_zero", all(value == 0 for value in odd_faces), measured=sorted(set(odd_faces)), expected=0)
    all_changed = materials.assign_faces_to_slot(multi, 0)
    checker.equal("assign_all_faces", all_changed, len(multi.data.polygons) // 2)
    checker.equal("all_faces_slot_zero", sorted({polygon.material_index for polygon in multi.data.polygons}), [0])

    report = materials.material_slot_report(multi)
    checker.equal("report_count", report["count"], 2)
    checker.equal("report_active", report["active_index"], 0)
    checker.equal("report_names", [slot["name"] for slot in report["slots"]], ["RedSlot", "BlueSlot"])

    # Invalid input --------------------------------------------------------
    checker.raises("reject_bad_color_length", ValueError, lambda: materials.create_principled_material("Bad", base_color=(1.0, 0.5)))
    checker.raises("reject_out_of_range_color", ValueError, lambda: materials.create_principled_material("Bad", base_color=(2.0, 0.0, 0.0)))
    checker.raises("reject_nonfinite_color", ValueError, lambda: materials.create_principled_material("Bad", base_color=(float("nan"), 0.0, 0.0)))
    checker.raises("reject_bad_metallic", ValueError, lambda: materials.create_principled_material("Bad", metallic=1.5))
    checker.raises("reject_bad_roughness", ValueError, lambda: materials.create_principled_material("Bad", roughness=-0.1))
    checker.raises("reject_bad_alpha", ValueError, lambda: materials.create_principled_material("Bad", alpha=2.0))
    checker.raises("reject_bad_transmission", ValueError, lambda: materials.create_principled_material("Bad", transmission=1.1))
    checker.raises("reject_bad_ior", ValueError, lambda: materials.create_principled_material("Bad", ior=0.5))
    checker.raises("reject_bad_blend_method", ValueError, lambda: materials.create_principled_material("Bad", blend_method="INVALID"))
    checker.raises("reject_bad_surface_method", ValueError, lambda: materials.create_principled_material("Bad", surface_render_method="INVALID"))
    checker.raises("reject_bad_emissive_strength", ValueError, lambda: materials.create_emissive_material("Bad", strength=-1.0))
    checker.raises("reject_noise_scale", ValueError, lambda: materials.add_noise_texture(noisy, scale=-1.0))
    checker.raises("reject_noise_bump", ValueError, lambda: materials.add_noise_texture(noisy, bump_strength=float("inf")))
    checker.raises("reject_non_material_assignment", TypeError, lambda: materials.assign_material(cube, "not a material"))
    checker.raises("reject_non_mesh_assignment", TypeError, lambda: materials.assign_material(bpy.data.cameras.new("CameraData"), metal))
    checker.raises("reject_missing_slot", ValueError, lambda: materials.assign_material(cube, metal, slot_index=5))
    checker.raises("reject_face_slot", ValueError, lambda: materials.assign_faces_to_slot(cube, 5))
    checker.raises("reject_face_index", ValueError, lambda: materials.assign_faces_to_slot(cube, 0, [9999]))
    checker.raises("reject_empty_slots", ValueError, lambda: materials.add_material_slots(cube, []))
    checker.raises("reject_non_material_slots", TypeError, lambda: materials.add_material_slots(cube, [metal, "bad"]))
    checker.raises("reject_non_material_report", TypeError, lambda: materials.material_slot_report(bpy.data.cameras.new("CameraData2")))

    # Demo -----------------------------------------------------------------
    demo = materials.create_materials_demo()
    checker.equal("demo_object_count", len(demo), 7)
    for label, obj in demo.items():
        checker.check("demo_{}_has_material".format(label), len(obj.material_slots) > 0, measured=len(obj.material_slots), expected="> 0")
        checker.check("demo_{}_slot_material".format(label), all(slot.material is not None for slot in obj.material_slots), measured=[slot.material.name if slot.material else None for slot in obj.material_slots], expected="all assigned")
    checker.equal("demo_multi_slot_count", len(demo["DemoMultiSlot"].material_slots), 2)
    checker.check(
        "demo_multi_slot_mixed_indices",
        len({polygon.material_index for polygon in demo["DemoMultiSlot"].data.polygons}) == 2,
        measured=sorted({polygon.material_index for polygon in demo["DemoMultiSlot"].data.polygons}),
        expected=[0, 1],
    )


run("materials", test)
