"""Independent Blender tests for references/geometry_nodes.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bpy
import geometry_nodes
import primitives


def test(checker):
    # Group interface ------------------------------------------------------
    group = geometry_nodes.create_instance_scatter_group("TestScatter")
    checker.check("group_is_geometry_nodes", isinstance(group, bpy.types.GeometryNodeTree), measured=type(group).__name__, expected="GeometryNodeTree")
    inputs = {item.name: item for item in group.interface.items_tree if getattr(item, "in_out", None) == "INPUT"}
    outputs = {item.name: item for item in group.interface.items_tree if getattr(item, "in_out", None) == "OUTPUT"}
    checker.equal("input_names", set(inputs), {"Geometry", "Count", "Radius", "Spacing", "Scale"})
    checker.equal("output_names", set(outputs), {"Geometry"})
    checker.equal("count_socket_type", inputs["Count"].socket_type, "NodeSocketInt")
    checker.equal("radius_socket_type", inputs["Radius"].socket_type, "NodeSocketFloat")
    checker.equal("geometry_socket_type", inputs["Geometry"].socket_type, "NodeSocketGeometry")
    checker.equal("count_default", inputs["Count"].default_value, 8)
    checker.close("radius_default", inputs["Radius"].default_value, 0.1)
    checker.close("spacing_default", inputs["Spacing"].default_value, 0.5)

    # Group nodes and links ------------------------------------------------
    node_types = {node.bl_idname for node in group.nodes}
    for required in (
        "NodeGroupInput",
        "NodeGroupOutput",
        "GeometryNodeMeshLine",
        "GeometryNodeMeshIcoSphere",
        "GeometryNodeInstanceOnPoints",
        "GeometryNodeRealizeInstances",
        "GeometryNodeJoinGeometry",
        "ShaderNodeCombineXYZ",
    ):
        checker.check("node_{}".format(required), required in node_types, measured=sorted(node_types), expected=required)
    checker.check("group_has_links", len(group.links) >= 9, measured=len(group.links), expected=">= 9")

    # Modifier assignment and evaluation -----------------------------------
    plane = primitives.create_plane("GNPlane", size=0.2)
    modifier = geometry_nodes.add_geometry_nodes_modifier(
        plane,
        group,
        inputs={"Count": 5, "Radius": 0.05, "Spacing": 0.1, "Scale": 1.0},
    )
    checker.equal("modifier_type", modifier.type, "NODES")
    checker.check("modifier_group", modifier.node_group == group, measured=modifier.node_group.name if modifier.node_group else None, expected=group.name)
    count_socket = inputs["Count"]
    checker.equal("modifier_count_socket", modifier[count_socket.identifier], 5)

    info = geometry_nodes.evaluated_geometry_info(plane)
    # 4 base-plane vertices + 5 icospheres (subdivisions=1 -> 12 verts, 20 faces).
    checker.equal("evaluated_vertex_count", info["vertices"], 4 + 5 * 12)
    checker.equal("evaluated_face_count", info["faces"], 1 + 5 * 20)
    checker.check("evaluated_has_base_geometry", info["faces"] > 5 * 20, measured=info["faces"], expected="> 100")
    checker.check("evaluated_realizes_instances", info["vertices"] > 4, measured=info["vertices"], expected="> 4")

    # Parameter changes re-evaluate ----------------------------------------
    geometry_nodes.set_modifier_input(modifier, group, "Count", 3)
    info = geometry_nodes.evaluated_geometry_info(plane)
    checker.equal("updated_vertex_count", info["vertices"], 4 + 3 * 12)
    checker.equal("updated_face_count", info["faces"], 1 + 3 * 20)

    # Spacing and radius affect evaluated bounds ---------------------------
    small = primitives.create_plane("GNSmall", size=0.02)
    small_mod = geometry_nodes.add_geometry_nodes_modifier(
        small, group, inputs={"Count": 2, "Radius": 0.1, "Spacing": 0.7, "Scale": 1.0}
    )
    small_info = geometry_nodes.evaluated_geometry_info(small)
    small_max_x = small_info["bounds_max"][0]
    geometry_nodes.set_modifier_input(small_mod, group, "Radius", 0.4)
    large_info = geometry_nodes.evaluated_geometry_info(small)
    checker.check(
        "radius_increases_bounds",
        large_info["bounds_max"][0] > small_max_x + 0.2,
        measured={"small": small_max_x, "large": large_info["bounds_max"][0]},
        expected="large > small + 0.2",
    )
    checker.check(
        "spacing_positions_instances",
        large_info["bounds_max"][0] > 0.9,
        measured=large_info["bounds_max"][0],
        expected="> 0.9",
    )

    # Invalid input --------------------------------------------------------
    checker.raises(
        "reject_unknown_input",
        ValueError,
        lambda: geometry_nodes.set_modifier_input(modifier, group, "DoesNotExist", 1),
    )
    checker.raises(
        "reject_geometry_input",
        ValueError,
        lambda: geometry_nodes.set_modifier_input(modifier, group, "Geometry", None),
    )
    other_group = geometry_nodes.create_instance_scatter_group("OtherGroup")
    checker.raises(
        "reject_group_mismatch",
        ValueError,
        lambda: geometry_nodes.set_modifier_input(modifier, other_group, "Count", 1),
    )
    checker.raises(
        "reject_non_mesh_modifier",
        TypeError,
        lambda: geometry_nodes.add_geometry_nodes_modifier(
            bpy.data.objects.new("CameraObject", bpy.data.cameras.new("CameraObjectData")), group
        ),
    )
    checker.raises(
        "reject_non_geometry_group",
        TypeError,
        lambda: geometry_nodes.add_geometry_nodes_modifier(plane, bpy.data.node_groups.new("ShaderGroup", "ShaderNodeTree")),
    )
    checker.raises(
        "reject_non_mesh_evaluation",
        TypeError,
        lambda: geometry_nodes.evaluated_geometry_info(bpy.data.objects.new("CameraObject2", bpy.data.cameras.new("CameraObjectData2"))),
    )

    # Demo -----------------------------------------------------------------
    demo = geometry_nodes.create_geometry_nodes_demo()
    checker.equal("demo_key_count", len(demo), 3)
    demo_info = geometry_nodes.evaluated_geometry_info(demo["object"])
    checker.check("demo_has_geometry", demo_info["faces"] > 0, measured=demo_info["faces"], expected="> 0")
    checker.check("demo_realizes_instances", demo_info["vertices"] > 4, measured=demo_info["vertices"], expected="> 4")


run("geometry_nodes", test)
