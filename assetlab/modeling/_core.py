"""Shared implementation helpers for high-level modeling modules."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import bpy
from mathutils import Matrix, Vector

from references import boolean_operations, extrusion, mesh_creation, primitives


Vector3 = Tuple[float, float, float]


def finite_vector(value: Sequence[float], label: str = "vector") -> Vector:
    """Return a finite three-component vector."""
    try:
        vector = Vector(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must contain three numeric components") from None
    if len(vector) != 3 or not all(math.isfinite(float(item)) for item in vector):
        raise ValueError(f"{label} must contain three finite components")
    return vector


def positive(value: float, label: str) -> float:
    """Return *value* as a finite positive float."""
    result = float(value)
    if not math.isfinite(result) or result <= 0.0:
        raise ValueError(f"{label} must be finite and positive")
    return result


def non_negative(value: float, label: str) -> float:
    """Return *value* as a finite non-negative float."""
    result = float(value)
    if not math.isfinite(result) or result < 0.0:
        raise ValueError(f"{label} must be finite and non-negative")
    return result


def integer(value: int, label: str, minimum: int = 1) -> int:
    """Return *value* as an integer no smaller than *minimum*."""
    if isinstance(value, bool) or int(value) != value or int(value) < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}")
    return int(value)


def segment(start: Sequence[float], end: Sequence[float]) -> Tuple[Vector, Vector, Vector, float]:
    """Validate endpoints and return start, end, unit direction and length."""
    first = finite_vector(start, "start")
    last = finite_vector(end, "end")
    delta = last - first
    length = delta.length
    if length <= 1e-9:
        raise ValueError("start and end must be distinct")
    return first, last, delta / length, length


def frame_matrix(
    origin: Sequence[float],
    z_axis: Sequence[float],
    up_hint: Sequence[float] = (0.0, 0.0, 1.0),
) -> Matrix:
    """Build a stable right-handed local-to-world frame with explicit local Z.

    ``up_hint`` selects roll.  When it is parallel to Z, a deterministic least-
    parallel world axis is used instead.
    """
    origin_v = finite_vector(origin, "origin")
    z = finite_vector(z_axis, "z_axis")
    if z.length <= 1e-9:
        raise ValueError("z_axis must be non-zero")
    z.normalize()
    hint = finite_vector(up_hint, "up_hint")
    if hint.length <= 1e-9:
        raise ValueError("up_hint must be non-zero")
    hint.normalize()
    if abs(z.dot(hint)) > 0.999:
        choices = (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)))
        hint = min(choices, key=lambda axis: abs(z.dot(axis)))
    x = hint.cross(z).normalized()
    y = z.cross(x).normalized()
    return Matrix(((x.x, y.x, z.x, origin_v.x),
                   (x.y, y.y, z.y, origin_v.y),
                   (x.z, y.z, z.z, origin_v.z),
                   (0.0, 0.0, 0.0, 1.0)))


def orient_along_segment(obj: bpy.types.Object, start: Sequence[float], end: Sequence[float],
                         up_hint: Sequence[float] = (0.0, 0.0, 1.0)) -> bpy.types.Object:
    """Place a local-Z-aligned object midway between endpoints."""
    first, last, direction, _ = segment(start, end)
    obj.matrix_world = frame_matrix((first + last) * 0.5, direction, up_hint)
    bpy.context.view_layer.update()
    return obj


def box_between(name: str, start: Sequence[float], end: Sequence[float],
                width: float, depth: float,
                up_hint: Sequence[float] = (0.0, 0.0, 1.0)) -> bpy.types.Object:
    """Create a solid box whose local Z axis spans two world endpoints."""
    _, _, _, length = segment(start, end)
    obj = primitives.create_box(name, (positive(width, "width"), positive(depth, "depth"), length))
    return orient_along_segment(obj, start, end, up_hint)


def cylinder_between(name: str, start: Sequence[float], end: Sequence[float],
                     radius: float, vertices: int = 24,
                     up_hint: Sequence[float] = (0.0, 0.0, 1.0)) -> bpy.types.Object:
    """Create a capped cylinder whose local Z axis spans two world endpoints."""
    _, _, _, length = segment(start, end)
    obj = primitives.create_cylinder(name, positive(radius, "radius"), length,
                                     vertices=integer(vertices, "vertices", 3))
    return orient_along_segment(obj, start, end, up_hint)


def profile_between(name: str, profile: Iterable[Sequence[float]],
                    start: Sequence[float], end: Sequence[float],
                    up_hint: Sequence[float] = (0.0, 0.0, 1.0)) -> bpy.types.Object:
    """Extrude a 2D profile along local Z and place it between endpoints."""
    _, _, _, length = segment(start, end)
    obj = extrusion.extrude_profile(name, list(profile), depth=length)
    return orient_along_segment(obj, start, end, up_hint)


def hollow_between(name: str, outer: Iterable[Sequence[float]], inner: Iterable[Sequence[float]],
                   start: Sequence[float], end: Sequence[float],
                   up_hint: Sequence[float] = (0.0, 0.0, 1.0)) -> bpy.types.Object:
    """Extrude a closed hollow profile and place it between endpoints."""
    _, _, _, length = segment(start, end)
    obj = extrusion.hollow_section(name, list(outer), list(inner), depth=length)
    return orient_along_segment(obj, start, end, up_hint)


def assign_material(obj: bpy.types.Object, material: bpy.types.Material | None) -> bpy.types.Object:
    """Append an optional Blender material to an object and return the object."""
    if material is not None:
        obj.data.materials.append(material)
    return obj


def manifold_difference(target: bpy.types.Object, cutter: bpy.types.Object) -> bpy.types.Object:
    """Apply and validate a MANIFOLD difference, safely caching modifier name."""
    target_info = boolean_operations.require_solid(target, "target", min_volume=0.0)
    cutter_info = boolean_operations.require_solid(cutter, "cutter", min_volume=0.0)
    modifier = boolean_operations.add_boolean_modifier(target, cutter, operation="DIFFERENCE",
                                                       solver="MANIFOLD")
    modifier_name = modifier.name
    boolean_operations.apply_modifier(target, modifier_name)
    boolean_operations.remove_cutter(cutter)
    boolean_operations.validate_boolean_result(
        target, "DIFFERENCE", target_info["signed_volume"], cutter_info["signed_volume"]
    )
    return target


@dataclass
class Assembly:
    """Editable multi-object result with named parts and world attachments."""

    name: str
    objects: List[bpy.types.Object]
    parts: Dict[str, Any] = field(default_factory=dict)
    attachments: Dict[str, Vector3] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.objects:
            raise ValueError("an assembly must contain at least one object")
        self.parts = self.parts or {obj.name: obj for obj in self.objects}

    def set_parent(self, parent: bpy.types.Object | None = None) -> bpy.types.Object:
        """Parent all parts to an empty while preserving world transforms."""
        if parent is None:
            parent = bpy.data.objects.new(self.name, None)
            bpy.context.scene.collection.objects.link(parent)
        bpy.context.view_layer.update()
        worlds = [obj.matrix_world.copy() for obj in self.objects]
        for obj, world in zip(self.objects, worlds):
            obj.parent = parent
            obj.matrix_world = world
        bpy.context.view_layer.update()
        return parent
