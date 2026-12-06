"""Deterministic two-link hydraulic fixture shared by BAL-008 tests.

The fixture is intentionally general-purpose: a stationary base, two serial
revolute links, two named mating frames and two independent hydraulic actuators.
It uses only the public ``mechanical_assembly`` API and real Blender meshes.
"""

from __future__ import annotations

import bpy

from assetlab.modeling import mechanical_assembly as ma
from references import primitives


def build_fixture(name: str = "BAL008Fixture"):
    """Reset the scene and return a posed multi-link assembly."""
    bpy.ops.wm.read_factory_settings(use_empty=True)

    base_body = primitives.create_box(
        f"{name}_BaseBody", (1.2, 0.8, 0.4), location=(0.0, 0.0, 0.2)
    )
    assembly = ma.MechanicalAssembly(name)
    assembly.add_component("base", [base_body], stationary=True)
    assembly.add_attachment("base", "hinge", (0.0, 0.0, 0.6), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.add_attachment("base", "lift", (0.2, 0.0, 0.25), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))

    link1_body = primitives.create_box(
        f"{name}_Link1Body", (2.0, 0.25, 0.20), location=(1.0, 0.0, 0.6)
    )
    assembly.add_component("link1", [link1_body], location=(0.0, 0.0, 0.6))
    assembly.add_attachment("link1", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.add_attachment("link1", "end", (2.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.add_attachment("link1", "lift", (1.2, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.add_attachment("link1", "lift2", (1.5, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.mate("link1", "root", "base", "hinge")
    assembly.add_joint(
        "hinge1",
        "base",
        "link1",
        origin=(0.0, 0.0, 0.6),
        axis=(0.0, 1.0, 0.0),
        limits_degrees=(-20.0, 30.0),
        angle_degrees=0.0,
    )

    link2_body = primitives.create_box(
        f"{name}_Link2Body", (2.0, 0.20, 0.16), location=(3.0, 0.0, 0.6)
    )
    assembly.add_component("link2", [link2_body], location=(2.0, 0.0, 0.6))
    assembly.add_attachment("link2", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.add_attachment("link2", "end", (2.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.add_attachment("link2", "lift2", (0.5, 0.0, 0.15), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    assembly.mate("link2", "root", "link1", "end")
    assembly.add_joint(
        "hinge2",
        "link1",
        "link2",
        origin=(2.0, 0.0, 0.0),
        axis=(0.0, 1.0, 0.0),
        limits_degrees=(-35.0, 35.0),
        angle_degrees=0.0,
    )

    assembly.connect_actuator(
        "lift1",
        "base",
        "lift",
        "link1",
        "lift",
        barrel_length=0.8,
        stroke=0.5,
        min_engagement=0.15,
        barrel_radius=0.075,
        rod_radius=0.025,
        pin_radius=0.020,
    )
    assembly.connect_actuator(
        "lift2",
        "link1",
        "lift2",
        "link2",
        "lift2",
        barrel_length=0.75,
        stroke=0.5,
        min_engagement=0.15,
        barrel_radius=0.060,
        rod_radius=0.020,
        pin_radius=0.016,
    )

    assembly.define_pose("default", {"hinge1": 0.0, "hinge2": 0.0}, default=True)
    assembly.define_pose("alternate", {"hinge1": 25.0, "hinge2": -20.0})
    assembly.define_pose("stowed", {"hinge1": -15.0, "hinge2": -30.0})
    return assembly
