"""Principled BSDF materials, procedural noise and material slot assignment.

Blender 4.5 renamed several Principled BSDF inputs. The names used here are the
4.5 names; older tutorials often reference ``Specular`` or ``Transmission``,
which no longer exist:

* ``Base Color``, ``Metallic``, ``Roughness``, ``IOR``, ``Alpha``
* ``Transmission Weight`` (glass/transmission, replaces ``Transmission``)
* ``Specular IOR Level`` (replaces ``Specular``)
* ``Emission Color`` and ``Emission Strength``

Cycles evaluates alpha and transmission directly. ``blend_method`` and
``surface_render_method`` only affect EEVEE, but setting them keeps materials
consistent if the scene is later viewed in EEVEE.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/materials.py
"""

import math

import bpy


def _validate_color(color, name="color"):
    values = [float(value) for value in color]
    if len(values) == 3:
        values.append(1.0)
    if len(values) != 4:
        raise ValueError("{} must have three or four components".format(name))
    if not all(math.isfinite(value) for value in values):
        raise ValueError("{} contains a non-finite component".format(name))
    if not all(0.0 <= value <= 1.0 for value in values):
        raise ValueError("{} components must be between 0 and 1".format(name))
    return tuple(values)


def _require_material(material):
    if not isinstance(material, bpy.types.Material):
        raise TypeError("expected a Blender material")
    return material


def _require_material_object(obj):
    if not hasattr(obj, "type") or obj.type != "MESH":
        raise TypeError("material assignment requires a mesh object")
    return obj


def principled_node(material):
    """Return the Principled BSDF node, creating and connecting one if needed."""
    _require_material(material)
    if not material.use_nodes:
        material.use_nodes = True
    tree = material.node_tree
    node = next((item for item in tree.nodes if item.type == "BSDF_PRINCIPLED"), None)
    if node is None:
        node = tree.nodes.new("ShaderNodeBsdfPrincipled")
        output = next((item for item in tree.nodes if item.type == "OUTPUT_MATERIAL"), None)
        if output is None:
            output = tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(node.outputs["BSDF"], output.inputs["Surface"])
    return node


def create_principled_material(
    name="Material",
    base_color=(0.8, 0.8, 0.8, 1.0),
    metallic=0.0,
    roughness=0.5,
    ior=1.45,
    alpha=1.0,
    transmission=0.0,
    emission_color=(0.0, 0.0, 0.0, 1.0),
    emission_strength=0.0,
    blend_method=None,
    surface_render_method=None,
    use_backface_culling=False,
):
    """Create a Principled BSDF material and return it.

    ``base_color``, ``emission_color`` and ``alpha`` control surface appearance.
    ``metallic`` 0 is dielectric and 1 is fully metallic. ``transmission`` 1 with
    low roughness produces glass. For visible alpha transparency also set
    ``blend_method='BLEND'`` (EEVEE) and a low alpha value.

    Values are validated rather than silently clamped, so invalid inputs fail
    early instead of producing a subtly wrong material.
    """
    base_color = _validate_color(base_color, "base_color")
    emission_color = _validate_color(emission_color, "emission_color")
    metallic = float(metallic)
    roughness = float(roughness)
    ior = float(ior)
    alpha = float(alpha)
    transmission = float(transmission)
    emission_strength = float(emission_strength)
    for label, value in (
        ("metallic", metallic),
        ("roughness", roughness),
        ("alpha", alpha),
        ("transmission", transmission),
        ("emission_strength", emission_strength),
    ):
        if not math.isfinite(value) or not (0.0 <= value <= 1.0):
            raise ValueError("{} must be finite and between 0 and 1".format(label))
    if not math.isfinite(ior) or ior < 1.0:
        raise ValueError("ior must be finite and at least 1.0")
    if blend_method is not None and blend_method not in {"OPAQUE", "CLIP", "HASHED", "BLEND"}:
        raise ValueError("blend_method must be OPAQUE, CLIP, HASHED or BLEND")
    if surface_render_method is not None and surface_render_method not in {"DITHERED", "BLENDED"}:
        raise ValueError("surface_render_method must be DITHERED or BLENDED")

    material = bpy.data.materials.new(name)
    material.use_nodes = True
    node = principled_node(material)
    node.inputs["Base Color"].default_value = base_color
    node.inputs["Metallic"].default_value = metallic
    node.inputs["Roughness"].default_value = roughness
    node.inputs["IOR"].default_value = ior
    node.inputs["Alpha"].default_value = alpha
    node.inputs["Transmission Weight"].default_value = transmission
    node.inputs["Emission Color"].default_value = emission_color
    node.inputs["Emission Strength"].default_value = emission_strength
    material.use_backface_culling = bool(use_backface_culling)
    if blend_method is not None:
        material.blend_method = blend_method
        # In Blender 4.5 BLEND maps to the BLENDED surface method, while HASHED
        # uses dithered transparency. Forcing BLENDED for HASHED converts the
        # material to BLEND, so keep HASHED on the dithered path.
        material.surface_render_method = "BLENDED" if blend_method == "BLEND" else "DITHERED"
    if surface_render_method is not None:
        material.surface_render_method = surface_render_method
    material.diffuse_color = base_color
    return material


def create_metal_material(name="Metal", base_color=(0.8, 0.8, 0.85, 1.0), roughness=0.2):
    """Create a fully metallic material (Metallic = 1)."""
    return create_principled_material(
        name=name,
        base_color=base_color,
        metallic=1.0,
        roughness=roughness,
    )


def create_dielectric_material(name="Dielectric", base_color=(0.8, 0.8, 0.8, 1.0), roughness=0.4, ior=1.45):
    """Create a non-metallic (dielectric) material with a configurable IOR."""
    return create_principled_material(
        name=name,
        base_color=base_color,
        metallic=0.0,
        roughness=roughness,
        ior=ior,
    )


def create_glass_material(name="Glass", color=(0.9, 0.95, 1.0, 1.0), roughness=0.02, ior=1.45):
    """Create a transmissive glass material using ``Transmission Weight``."""
    return create_principled_material(
        name=name,
        base_color=color,
        metallic=0.0,
        roughness=roughness,
        ior=ior,
        transmission=1.0,
        blend_method="HASHED",
    )


def create_emissive_material(name="Emissive", color=(1.0, 0.5, 0.1, 1.0), strength=5.0):
    """Create a material that emits light.

    ``strength`` is not limited to 1: emission strength is a multiplier and may
    be any finite non-negative value. ``Emission Color`` supplies the tint.
    """
    strength = float(strength)
    if not math.isfinite(strength) or strength < 0.0:
        raise ValueError("strength must be finite and non-negative")
    color = _validate_color(color, "color")
    material = create_principled_material(
        name=name,
        base_color=(0.0, 0.0, 0.0, 1.0),
        roughness=0.5,
        emission_color=color,
        emission_strength=min(strength, 1.0),
    )
    principled_node(material).inputs["Emission Strength"].default_value = strength
    return material


def create_transparent_material(name="Transparent", color=(0.8, 0.9, 1.0, 0.25)):
    """Create an alpha-transparent material for glass panes and decals.

    Blender 4.5 uses the Principled BSDF ``Alpha`` input. Set the material blend
    method to ``BLEND`` so the transparency is also visible in EEVEE; Cycles uses
    the alpha value directly.
    """
    color = _validate_color(color, "color")
    return create_principled_material(
        name=name,
        base_color=(color[0], color[1], color[2], 1.0),
        roughness=0.1,
        alpha=color[3],
        blend_method="BLEND",
        use_backface_culling=True,
    )


def add_noise_texture(
    material,
    scale=5.0,
    detail=2.0,
    roughness=0.5,
    color_a=(0.05, 0.05, 0.05, 1.0),
    color_b=(0.85, 0.85, 0.85, 1.0),
    bump_strength=0.2,
    bump_distance=0.02,
):
    """Add a procedural noise texture to a material's Base Color and Normal.

    The noise ``Fac`` output drives a Color Ramp (two colors) into ``Base Color``
    and a Bump node into ``Normal``. Returns ``{"noise", "ramp", "bump"}`` for
    further editing. Noise is generated in object/generated texture space, so it
    needs no UV map, but it is not exported to FBX/GLB as procedural data.
    """
    _require_material(material)
    material.use_nodes = True
    tree = material.node_tree
    principled = principled_node(material)

    color_a = _validate_color(color_a, "color_a")
    color_b = _validate_color(color_b, "color_b")
    for label, value in (("scale", scale), ("detail", detail), ("roughness", roughness)):
        value = float(value)
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("{} must be finite and non-negative".format(label))
    if not math.isfinite(float(bump_strength)) or float(bump_strength) < 0.0:
        raise ValueError("bump_strength must be finite and non-negative")
    if not math.isfinite(float(bump_distance)) or float(bump_distance) < 0.0:
        raise ValueError("bump_distance must be finite and non-negative")

    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = float(scale)
    noise.inputs["Detail"].default_value = float(detail)
    noise.inputs["Roughness"].default_value = float(roughness)

    ramp = tree.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = color_a
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = color_b

    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = float(bump_strength)
    bump.inputs["Distance"].default_value = float(bump_distance)

    tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], principled.inputs["Base Color"])
    tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], principled.inputs["Normal"])
    return {"noise": noise, "ramp": ramp, "bump": bump}


def assign_material(obj, material, slot_index=None):
    """Assign a material to a mesh object and return the slot index.

    Without ``slot_index`` the material is appended as a new slot (or an existing
    slot with the same material is reused). With ``slot_index`` the material
    replaces that slot; the index must already exist. The assigned slot also
    becomes the object's active material index.
    """
    _require_material_object(obj)
    _require_material(material)
    if slot_index is None:
        index = next(
            (i for i, slot in enumerate(obj.material_slots) if slot.material == material),
            None,
        )
        if index is None:
            obj.data.materials.append(material)
            index = len(obj.data.materials) - 1
    else:
        index = int(slot_index)
        if index < 0 or index >= len(obj.material_slots):
            raise ValueError("slot_index must be between 0 and {}".format(len(obj.material_slots) - 1))
        obj.data.materials[index] = material
    obj.active_material_index = index
    return index


def add_material_slots(obj, materials):
    """Append several materials and return their slot indices.

    Useful for asset parts that need distinct surface materials in one mesh. The
    first material becomes active.
    """
    _require_material_object(obj)
    if not materials:
        raise ValueError("materials must contain at least one material")
    indices = [assign_material(obj, material) for material in materials]
    if indices:
        obj.active_material_index = indices[0]
    return indices


def assign_faces_to_slot(obj, slot_index, face_indices=None):
    """Assign faces to a material slot.

    ``face_indices=None`` assigns every face. Returns the number of faces whose
    material index changed to ``slot_index``.
    """
    _require_material_object(obj)
    slot_index = int(slot_index)
    if slot_index < 0 or slot_index >= len(obj.material_slots):
        raise ValueError("slot_index does not reference an existing material slot")
    if face_indices is None:
        targets = obj.data.polygons
    else:
        indices = [int(index) for index in face_indices]
        if any(index < 0 or index >= len(obj.data.polygons) for index in indices):
            raise ValueError("face_indices contains an out-of-range polygon index")
        targets = [obj.data.polygons[index] for index in indices]
    changed = 0
    for polygon in targets:
        if polygon.material_index != slot_index:
            polygon.material_index = slot_index
            changed += 1
    obj.data.update()
    return changed


def material_slot_report(obj):
    """Return a summary of an object's material slots."""
    _require_material_object(obj)
    return {
        "count": len(obj.material_slots),
        "active_index": obj.active_material_index,
        "slots": [
            {
                "index": index,
                "name": slot.material.name if slot.material else None,
            }
            for index, slot in enumerate(obj.material_slots)
        ],
    }


def create_materials_demo():
    """Create representative materials on a row of shaded spheres."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_uv_sphere

    created = {}
    specs = [
        ("DemoMetal", create_metal_material("DemoMetalMaterial", roughness=0.18)),
        ("DemoDielectric", create_dielectric_material("DemoDielectricMaterial", roughness=0.6)),
        ("DemoGlass", create_glass_material("DemoGlassMaterial")),
        ("DemoEmissive", create_emissive_material("DemoEmissiveMaterial", strength=4.0)),
        ("DemoTransparent", create_transparent_material("DemoTransparentMaterial")),
    ]
    for index, (label, material) in enumerate(specs):
        sphere = create_uv_sphere(label, radius=0.45, segments=24, ring_count=12)
        sphere.location.x = index * 1.1
        assign_material(sphere, material)
        created[label] = sphere

    noisy = create_principled_material("DemoNoiseMaterial", roughness=0.6)
    add_noise_texture(noisy, scale=6.0, detail=3.0)
    noise_sphere = create_uv_sphere("DemoNoise", radius=0.45, segments=24, ring_count=12)
    noise_sphere.location.x = len(specs) * 1.1
    assign_material(noise_sphere, noisy)

    multi = create_uv_sphere("DemoMultiSlot", radius=0.45, segments=24, ring_count=12)
    multi.location.x = (len(specs) + 1) * 1.1
    add_material_slots(multi, [create_metal_material("DemoSlotMetal"), noisy])
    assign_faces_to_slot(multi, 1, range(0, len(multi.data.polygons), 2))
    created["DemoNoise"] = noise_sphere
    created["DemoMultiSlot"] = multi
    return created


if __name__ == "__main__":
    demo = create_materials_demo()
    print("Materials demonstration:")
    for label, obj in demo.items():
        report = material_slot_report(obj)
        print(
            "  {:16s} name={:18s} slots={} active={} materials={}".format(
                label,
                obj.name,
                report["count"],
                report["active_index"],
                [slot["name"] for slot in report["slots"]],
            )
        )
