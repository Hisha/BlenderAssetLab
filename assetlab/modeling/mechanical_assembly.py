"""Reusable mechanical assembly: components, frames, mates, joints and actuators.

The module is a thin, explicit layer over the existing BAL-005/BAL-006 geometry
builders.  It adds:

* component registration with a real root object and named object-local
  attachment frames;
* world-preserving parenting and deterministic mating;
* fixed and revolute joints with explicit origin, axis and limits;
* named poses applied atomically;
* hydraulic actuators whose editable geometry follows two moving attachment
  frames while barrel length, rod length and positive engagement are preserved;
* a JSON manifest stored in the blend (and optionally on disk) that is
  sufficient for an independent validator to reconstruct the connection model.

All dimensions are metres.  Attachment frames use local +Z as the outward
mating normal and local +Y as close as possible to ``up_hint``.  The module does
not run physics, collision detection, inverse kinematics or engineering
certification.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

import bpy
from mathutils import Matrix, Vector

from . import hydraulic_systems, modular_connections
from ._core import Assembly, finite_vector, frame_matrix, positive

MANIFEST_SCHEMA = "blenderassetlab.mechanical-assembly.v1"
MANIFEST_TEXT = "BAL_ASSEMBLY_MANIFEST"
DEFAULT_TOLERANCES = {
    "mating_position_m": 1e-4,
    "mating_angle_degrees": 0.05,
    "joint_origin_m": 1e-5,
    "joint_angle_degrees": 1e-4,
    "hydraulic_mount_m": 0.02,
    "hydraulic_axis_degrees": 1.0,
    "hydraulic_length_m": 1e-3,
    "stationary_root_m": 1e-5,
    "stationary_root_degrees": 1e-4,
}


def _ensure_update() -> None:
    bpy.context.view_layer.update()


def _unit(value, label: str) -> Vector:
    vector = finite_vector(value, label)
    if vector.length <= 1e-9:
        raise ValueError(f"{label} must be non-zero")
    return vector.normalized()


def _finite(value, label: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite")
    return result


def _matrix_values(matrix: Matrix) -> list[float]:
    return [float(value) for row in matrix for value in row]


def _matrix_from_values(values: Sequence[float], label: str) -> Matrix:
    if len(values) != 16:
        raise ValueError(f"{label} must contain 16 matrix values")
    return Matrix([list(values[0:4]), list(values[4:8]), list(values[8:12]), list(values[12:16])])


def _unit_scale(obj: bpy.types.Object, label: str) -> None:
    """Reject non-unit or reflected object transforms.

    The assembly layer uses metres and rigid transforms.  Non-unit object scale
    would make attachment frames, hydraulic lengths and signed volumes ambiguous,
    so callers must apply scale before registering geometry.
    """
    scale = obj.matrix_world.to_scale()
    if obj.matrix_world.determinant() <= 0.0 or any(abs(float(value) - 1.0) > 1e-5 for value in scale):
        raise ValueError(
            f"{label} must use unit positive scale (got {tuple(round(float(v), 8) for v in scale)})"
        )


def _manifest_locals(item: dict, key: str):
    """Resolve optional stored part-local matrices for an actuator group."""
    if key not in item:
        return None
    result = []
    for entry in item[key]:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError(f"actuator {key} entries must be [object_name, matrix]")
        obj = bpy.data.objects.get(entry[0])
        if obj is None:
            raise ValueError(f"actuator local part is missing: {entry[0]!r}")
        result.append((obj, _matrix_from_values(entry[1], f"actuator {key} matrix")))
    return result


def _attachment_frame(name: str, local: Matrix):
    normal = (local.to_3x3() @ Vector((0, 0, 1))).normalized()
    up = (local.to_3x3() @ Vector((0, 1, 0))).normalized()
    return modular_connections.AttachmentFrame(
        name, tuple(local.translation), tuple(normal), tuple(up), local.copy()
    )


def _ancestors(obj: bpy.types.Object) -> list[bpy.types.Object]:
    result = []
    current = obj
    while current is not None:
        result.append(current)
        current = current.parent
    return result


def _is_ancestor(candidate: bpy.types.Object, obj: bpy.types.Object) -> bool:
    """Return True when *candidate* is an ancestor of *obj* (or equal)."""
    return candidate in _ancestors(obj)


def parent_preserving_world(child: bpy.types.Object, parent: bpy.types.Object) -> bpy.types.Object:
    """Parent *child* to *parent* without changing the child's world transform.

    Cycles and self-parenting are rejected before any mutation.
    """
    if not isinstance(child, bpy.types.Object) or not isinstance(parent, bpy.types.Object):
        raise TypeError("child and parent must be Blender objects")
    if child is parent:
        raise ValueError("an object cannot be parented to itself")
    if _is_ancestor(child, parent):
        raise ValueError("parenting would create a cycle")
    _ensure_update()
    world = child.matrix_world.copy()
    child.parent = parent
    child.matrix_world = world
    _ensure_update()
    return child


@dataclass(frozen=True)
class Attachment:
    """Named attachment frame expressed in component-root local coordinates."""

    name: str
    component: str
    matrix: Matrix
    origin: tuple[float, float, float]
    normal: tuple[float, float, float]
    up_hint: tuple[float, float, float]


@dataclass
class Component:
    """Explicit assembly component with a root object and real part references."""

    name: str
    root: bpy.types.Object
    parts: list[bpy.types.Object] = field(default_factory=list)
    attachments: dict[str, Attachment] = field(default_factory=dict)
    stationary: bool = False
    metadata: dict = field(default_factory=dict)


@dataclass
class Mate:
    """Persistent fixed alignment between two named attachment frames."""

    name: str
    source_component: str
    source_attachment: str
    target_component: str
    target_attachment: str
    offset_m: float
    twist_degrees: float


@dataclass
class Joint:
    """Fixed or revolute connection with explicit parent-local origin and axis."""

    name: str
    parent: str
    child: str
    kind: str
    origin: Vector
    axis: Vector
    limits: tuple[float, float]
    rest_local: Matrix
    angle: float
    marker: bpy.types.Object | None = None


@dataclass
class Actuator:
    """Hydraulic actuator following two independently moving attachments."""

    name: str
    component_a: str
    attachment_a: str
    component_b: str
    attachment_b: str
    barrel_length: float
    rod_length: float
    stroke: float
    min_engagement: float
    barrel_radius: float
    rod_radius: float
    barrel: bpy.types.Object
    rod: bpy.types.Object
    barrel_group: list[bpy.types.Object]
    rod_group: list[bpy.types.Object]
    barrel_locals: list[tuple[bpy.types.Object, Matrix]]
    rod_locals: list[tuple[bpy.types.Object, Matrix]]


def _matrix_rotation_difference_degrees(first: Matrix, second: Matrix) -> float:
    delta = first.to_3x3().transposed() @ second.to_3x3()
    angle = math.degrees(delta.to_quaternion().angle)
    return min(angle, 360.0 - angle)


def _set_root_world(component: Component, world: Matrix) -> None:
    component.root.matrix_world = world.copy()
    _ensure_update()


@dataclass
class MechanicalAssembly:
    """Owns components, mates, joints, actuators and named poses for one asset."""

    name: str
    components: dict[str, Component] = field(default_factory=dict)
    joints: dict[str, Joint] = field(default_factory=dict)
    mates: list[Mate] = field(default_factory=list)
    actuators: dict[str, Actuator] = field(default_factory=dict)
    poses: dict[str, dict[str, float]] = field(default_factory=dict)
    default_pose: str | None = None
    tolerances: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_TOLERANCES))
    metadata: dict = field(default_factory=dict)

    # -- components and attachments -------------------------------------
    def add_component(
        self,
        name: str,
        parts: Iterable[bpy.types.Object] | None = None,
        *,
        root: bpy.types.Object | None = None,
        location=(0.0, 0.0, 0.0),
        rotation: Matrix | None = None,
        stationary: bool = False,
        metadata: dict | None = None,
    ) -> Component:
        """Register a component with a real root and world-preserved parts.

        When *root* is omitted an empty named ``<assembly>_<name>_Root`` is
        created at *location* and optional *rotation*.  Existing parts keep
        their current world transforms.
        """
        key = str(name).strip()
        if not key:
            raise ValueError("component name must not be empty")
        if key in self.components:
            raise ValueError(f"duplicate component: {key}")
        if root is not None and not isinstance(root, bpy.types.Object):
            raise TypeError("root must be a Blender object")
        if root is not None:
            _unit_scale(root, f"component {key!r} root")
        part_list = list(parts or [])
        for part in part_list:
            if not isinstance(part, bpy.types.Object):
                raise TypeError("parts must be Blender objects")
            _unit_scale(part, f"component {key!r} part {part.name!r}")
        if root is None:
            world = Matrix.Translation(finite_vector(location, "location"))
            if rotation is not None:
                if not isinstance(rotation, Matrix):
                    raise TypeError("rotation must be a Matrix")
                world = world @ rotation
            root = bpy.data.objects.new(f"{self.name}_{key}_Root", None)
            bpy.context.scene.collection.objects.link(root)
            root.empty_display_type = "PLAIN_AXES"
            root.matrix_world = world
            _ensure_update()
        for part in part_list:
            parent_preserving_world(part, root)
        component = Component(key, root, part_list, {}, bool(stationary), dict(metadata or {}))
        self.components[key] = component
        root["bal_assembly_name"] = self.name
        root["bal_component_name"] = key
        root["bal_component_stationary"] = bool(stationary)
        return component

    def require_component(self, name: str) -> Component:
        try:
            return self.components[name]
        except KeyError:
            raise KeyError(f"unknown component: {name!r}") from None

    def add_attachment(
        self,
        component: str,
        name: str,
        origin=(0.0, 0.0, 0.0),
        normal=(0.0, 0.0, 1.0),
        up_hint=(0.0, 1.0, 0.0),
        *,
        part: bpy.types.Object | None = None,
    ) -> Attachment:
        """Add an explicit attachment frame to a component.

        ``origin``/``normal`` are expressed in the component-root local frame by
        default.  When *part* is supplied they are expressed in that part's local
        frame and converted to component-local coordinates.
        """
        comp = self.require_component(component)
        key = str(name).strip()
        if not key:
            raise ValueError("attachment name must not be empty")
        if key in comp.attachments:
            raise ValueError(f"duplicate attachment {key!r} on component {component!r}")
        local = frame_matrix(origin, normal, up_hint)
        if part is not None:
            if not isinstance(part, bpy.types.Object):
                raise TypeError("part must be a Blender object")
            if part not in comp.parts and part is not comp.root:
                raise ValueError("attachment part is not registered with the component")
            _ensure_update()
            world = part.matrix_world @ local
            local = comp.root.matrix_world.inverted() @ world
        normal_v = (local.to_3x3() @ Vector((0, 0, 1))).normalized()
        up_v = (local.to_3x3() @ Vector((0, 1, 0))).normalized()
        attachment = Attachment(
            key, component, local.copy(), tuple(local.translation), tuple(normal_v), tuple(up_v)
        )
        comp.attachments[key] = attachment
        return attachment

    def require_attachment(self, component: str, name: str) -> Attachment:
        comp = self.require_component(component)
        try:
            return comp.attachments[name]
        except KeyError:
            raise KeyError(f"unknown attachment {name!r} on component {component!r}") from None

    def attachment_world(self, component: str, name: str):
        """Resolve an attachment using the current evaluated root transform."""
        comp = self.require_component(component)
        attachment = self.require_attachment(component, name)
        _ensure_update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        world = comp.root.evaluated_get(depsgraph).matrix_world.copy() @ attachment.matrix
        return _attachment_frame(attachment.name, world)

    def set_component_world(self, component: str, world: Matrix, *, refresh: bool = True) -> None:
        """Set a component root world transform and optionally refresh actuators.

        The change is atomic: if actuator refresh is infeasible the complete
        scene state is restored before the error is raised.
        """
        if not isinstance(world, Matrix):
            raise TypeError("world must be a Matrix")
        comp = self.require_component(component)
        snapshot = self._snapshot()
        try:
            _set_root_world(comp, world)
            if refresh:
                self.refresh_actuators()
        except Exception:
            self._restore(snapshot)
            raise

    # -- mating ----------------------------------------------------------
    def mate(
        self,
        source_component: str,
        source_attachment: str,
        target_component: str,
        target_attachment: str,
        *,
        offset: float = 0.0,
        twist_degrees: float = 0.0,
        record: bool = True,
    ) -> Mate:
        """Align a source attachment to a target attachment and move the source.

        The source component is intentionally moved.  Both components and both
        frames must exist.  Mating a component into its own descendant is
        rejected before mutation to avoid cycles.
        """
        source = self.require_component(source_component)
        target = self.require_component(target_component)
        if source is target:
            raise ValueError("a component cannot be mated to itself")
        if _is_ancestor(source.root, target.root):
            raise ValueError("mating would create a cycle: source is an ancestor of target")
        _unit_scale(source.root, "mate source root")
        _unit_scale(target.root, "mate target root")
        source_local = self.require_attachment(source_component, source_attachment)
        target_world = self.attachment_world(target_component, target_attachment)
        source_frame = _attachment_frame(source_local.name, source_local.matrix)
        world = modular_connections.mating_transform(
            source_frame, target_world, float(offset), float(twist_degrees)
        )
        mate = Mate(
            f"{source_component}.{source_attachment}->{target_component}.{target_attachment}",
            source_component,
            source_attachment,
            target_component,
            target_attachment,
            float(offset),
            float(twist_degrees),
        )
        snapshot = self._snapshot()
        previous_mates = list(self.mates)
        try:
            _set_root_world(source, world)
            if record:
                self.mates = [item for item in self.mates if item.name != mate.name]
                self.mates.append(mate)
            self.refresh_actuators()
        except Exception:
            self.mates = previous_mates
            self._restore(snapshot)
            raise
        if record:
            source.root["bal_mate_names"] = json.dumps(
                sorted(item.name for item in self.mates)
            )
        return mate

    # -- joints, hierarchy and poses ------------------------------------
    def add_joint(
        self,
        name: str,
        parent: str,
        child: str,
        *,
        kind: str = "REVOLUTE",
        origin=None,
        axis=(0.0, 0.0, 1.0),
        limits_degrees=(-90.0, 90.0),
        angle_degrees: float = 0.0,
    ) -> Joint:
        """Create a fixed or revolute joint and parent the child atomically.

        ``origin`` and ``axis`` are parent-local.  When ``origin`` is omitted the
        child's current rest translation is used.  The child receives exactly
        one joint parent.  Cycles are rejected before any scene mutation.
        """
        key = str(name).strip()
        if not key:
            raise ValueError("joint name must not be empty")
        if key in self.joints:
            raise ValueError(f"duplicate joint: {key}")
        parent_comp = self.require_component(parent)
        child_comp = self.require_component(child)
        if parent_comp is child_comp:
            raise ValueError("a joint must connect two different components")
        if _is_ancestor(child_comp.root, parent_comp.root):
            raise ValueError("joint would create a cycle")
        if any(joint.child == child for joint in self.joints.values()):
            raise ValueError(f"component {child!r} already has a joint parent")
        _unit_scale(parent_comp.root, "joint parent root")
        _unit_scale(child_comp.root, "joint child root")
        mode = str(kind).upper()
        if mode not in {"FIXED", "REVOLUTE"}:
            raise ValueError("kind must be FIXED or REVOLUTE")
        _ensure_update()
        parent_world = parent_comp.root.matrix_world.copy()
        child_world = child_comp.root.matrix_world.copy()
        # Capture the rest relation before parenting so it is independent of the
        # current scene hierarchy.
        rest_local = parent_world.inverted() @ child_world
        if origin is None:
            origin_v = rest_local.translation.copy()
        else:
            origin_v = finite_vector(origin, "origin")
        axis_v = _unit(axis, "axis")
        angle = _finite(angle_degrees, "angle_degrees")
        if mode == "FIXED":
            limits = (0.0, 0.0)
            angle = 0.0
        else:
            if len(limits_degrees) != 2:
                raise ValueError("limits_degrees must contain two values")
            low = _finite(limits_degrees[0], "limit minimum")
            high = _finite(limits_degrees[1], "limit maximum")
            if low >= high:
                raise ValueError("joint limits must increase")
            if not low <= angle <= high:
                raise ValueError("joint angle lies outside its limits")
            limits = (low, high)
        parent_preserving_world(child_comp.root, parent_comp.root)
        marker = bpy.data.objects.new(f"{self.name}_{key}_Joint", None)
        bpy.context.scene.collection.objects.link(marker)
        marker.empty_display_type = "ARROWS"
        marker.matrix_world = parent_world @ frame_matrix(origin_v, axis_v, (0, 0, 1))
        parent_preserving_world(marker, parent_comp.root)
        marker["bal_joint_name"] = key
        marker["bal_assembly_name"] = self.name
        marker["bal_joint_kind"] = mode
        marker["bal_joint_axis"] = tuple(axis_v)
        marker["bal_joint_limits_degrees"] = tuple(limits)
        marker["bal_joint_angle_degrees"] = angle
        joint = Joint(key, parent, child, mode, origin_v, axis_v, limits, rest_local.copy(), angle, marker)
        self.joints[key] = joint
        if angle != 0.0:
            self.set_joint_angle(key, angle)
        return joint

    def _joint_world(self, joint: Joint, parent_world: Matrix, angle: float) -> Matrix:
        pivot = Matrix.Translation(joint.origin)
        rotation = Matrix.Rotation(math.radians(angle), 4, joint.axis)
        return parent_world @ pivot @ rotation @ pivot.inverted() @ joint.rest_local

    def _joint_depths(self) -> list[Joint]:
        depths: dict[str, int] = {}

        def depth(component: str) -> int:
            if component in depths:
                return depths[component]
            parents = [joint for joint in self.joints.values() if joint.child == component]
            if not parents:
                depths[component] = 0
            else:
                depths[component] = depth(parents[0].parent) + 1
            return depths[component]

        for joint in self.joints.values():
            depth(joint.child)
        return sorted(self.joints.values(), key=lambda joint: depth(joint.child))

    def _validate_angles(self, angles: dict[str, float]) -> dict[str, float]:
        unknown = sorted(set(angles) - set(self.joints))
        if unknown:
            raise KeyError("unknown joint(s): {}".format(", ".join(unknown)))
        result = {name: joint.angle for name, joint in self.joints.items()}
        for name, raw in angles.items():
            joint = self.joints[name]
            value = _finite(raw, f"angle for joint {name}")
            if joint.kind == "FIXED":
                if abs(value) > 1e-9:
                    raise ValueError(f"fixed joint {name!r} cannot rotate")
            elif not joint.limits[0] <= value <= joint.limits[1]:
                raise ValueError(
                    f"joint {name!r} angle {value} is outside limits {joint.limits}"
                )
            result[name] = value
        return result

    def _snapshot(self) -> tuple[dict[str, Matrix], dict[str, dict[str, Matrix]], dict[str, float]]:
        roots = {name: comp.root.matrix_world.copy() for name, comp in self.components.items()}
        actuators = {}
        for name, actuator in self.actuators.items():
            actuators[name] = {
                obj.name: obj.matrix_world.copy() for obj in actuator.barrel_group + actuator.rod_group
            }
        angles = {name: joint.angle for name, joint in self.joints.items()}
        return roots, actuators, angles

    def _restore(self, snapshot) -> None:
        roots, actuators, angles = snapshot
        for name, world in roots.items():
            self.components[name].root.matrix_world = world
        for name, objects in actuators.items():
            for obj_name, world in objects.items():
                bpy.data.objects[obj_name].matrix_world = world
        for name, angle in angles.items():
            self.joints[name].angle = angle
        _ensure_update()

    def apply_pose(self, pose: str | dict[str, float]) -> dict[str, float]:
        """Atomically apply a named or explicit pose to every joint.

        All angles are validated before mutation.  If an actuator becomes
        infeasible the complete scene state is restored before raising.
        """
        if isinstance(pose, str):
            try:
                raw = self.poses[pose]
            except KeyError:
                raise KeyError(f"unknown pose: {pose!r}") from None
        elif isinstance(pose, dict):
            raw = pose
        else:
            raise TypeError("pose must be a pose name or a joint-angle mapping")
        angles = self._validate_angles(dict(raw))
        snapshot = self._snapshot()
        try:
            for joint in self._joint_depths():
                _ensure_update()
                parent_world = self.components[joint.parent].root.matrix_world.copy()
                world = self._joint_world(joint, parent_world, angles[joint.name])
                self.components[joint.child].root.matrix_world = world
                _ensure_update()
                joint.angle = angles[joint.name]
                if joint.marker is not None:
                    joint.marker["bal_joint_angle_degrees"] = angles[joint.name]
            self.refresh_actuators()
        except Exception:
            self._restore(snapshot)
            raise
        return dict(angles)

    def set_joint_angle(self, joint_name: str, angle_degrees: float) -> dict[str, float]:
        """Set one joint angle and re-apply the complete current pose."""
        if joint_name not in self.joints:
            raise KeyError(f"unknown joint: {joint_name!r}")
        angles = {name: joint.angle for name, joint in self.joints.items()}
        angles[joint_name] = _finite(angle_degrees, "angle_degrees")
        return self.apply_pose(angles)

    def define_pose(self, name: str, angles: dict[str, float], *, default: bool = False) -> None:
        """Validate and store a named pose without changing the scene."""
        key = str(name).strip()
        if not key:
            raise ValueError("pose name must not be empty")
        self._validate_angles(dict(angles))
        self.poses[key] = {joint: float(value) for joint, value in angles.items()}
        if default:
            self.default_pose = key

    # -- hydraulic actuators --------------------------------------------
    def connect_actuator(
        self,
        name: str,
        component_a: str,
        attachment_a: str,
        component_b: str,
        attachment_b: str,
        *,
        barrel_length: float,
        stroke: float,
        rod_length: float | None = None,
        min_engagement: float = 0.10,
        barrel_radius: float = 0.10,
        rod_radius: float = 0.04,
        cap_width: float = 0.025,
        pin_radius: float = 0.030,
        material=None,
        rod_material=None,
    ) -> Actuator:
        """Create a two-attachment hydraulic actuator with fixed physical lengths.

        Closed mount distance is ``barrel_length``.  The mount distance must lie
        in ``[barrel_length, barrel_length + stroke]``.  The rod has a fixed
        physical length (default ``min_engagement + stroke``) and stays inside
        the barrel at every legal extension.
        """
        key = str(name).strip()
        if not key:
            raise ValueError("actuator name must not be empty")
        if key in self.actuators:
            raise ValueError(f"duplicate actuator: {key}")
        comp_a = self.require_component(component_a)
        comp_b = self.require_component(component_b)
        if comp_a is comp_b:
            raise ValueError("an actuator must connect two different components")
        _unit_scale(comp_a.root, "actuator component A root")
        _unit_scale(comp_b.root, "actuator component B root")
        self.require_attachment(component_a, attachment_a)
        self.require_attachment(component_b, attachment_b)
        base = Vector(self.attachment_world(component_a, attachment_a).origin)
        rod_end = Vector(self.attachment_world(component_b, attachment_b).origin)
        delta = rod_end - base
        distance = delta.length
        if distance <= 1e-9:
            raise ValueError("actuator mount points are coincident")
        direction = delta / distance
        barrel_length = positive(barrel_length, "barrel_length")
        stroke = positive(stroke, "stroke")
        min_engagement = positive(min_engagement, "min_engagement")
        barrel_radius = positive(barrel_radius, "barrel_radius")
        rod_radius = positive(rod_radius, "rod_radius")
        if rod_radius >= barrel_radius * 0.8:
            raise ValueError("rod_radius is too large for the barrel")
        if rod_length is None:
            rod_length = min_engagement + stroke
        rod_length = positive(rod_length, "rod_length")
        if rod_length <= stroke:
            raise ValueError("rod_length must exceed stroke for positive engagement")
        if rod_length > barrel_length + 1e-9:
            raise ValueError("rod_length must not exceed barrel_length")
        if rod_length - stroke < min_engagement - 1e-9:
            raise ValueError(
                "rod_length - stroke must be at least min_engagement for positive engagement"
            )
        tolerance = max(1e-6, barrel_length * 1e-5)
        extension = distance - barrel_length
        if extension < -tolerance or extension > stroke + tolerance:
            raise ValueError(
                f"mount distance {distance:.6f} m is outside "
                f"[{barrel_length:.6f}, {barrel_length + stroke:.6f}] m"
            )
        before_objects = set(bpy.data.objects)
        try:
            front = base + direction * barrel_length
            rod_inner = rod_end - direction * rod_length
            barrel = hydraulic_systems.cylinder_barrel(
                f"{key}_Barrel", base, front, barrel_radius, 36, material
            )
            caps = hydraulic_systems.end_caps(
                f"{key}_Caps", base, front, direction, barrel_radius, rod_radius, cap_width, material
            )
            base_clevis = hydraulic_systems.clevis_mount(
                f"{key}_BaseClevis",
                base,
                direction,
                pin_radius,
                max(pin_radius * 2.2, barrel_radius * 0.72),
                max(cap_width * 1.5, pin_radius * 1.2),
                max(barrel_radius * 0.42, pin_radius * 1.3),
                material,
            )
            rod = hydraulic_systems.piston_rod(
                f"{key}_Rod", rod_inner, rod_end, rod_radius, 28, rod_material or material
            )
            rod_clevis = hydraulic_systems.clevis_mount(
                f"{key}_RodClevis",
                rod_end,
                direction,
                pin_radius,
                max(pin_radius * 1.8, rod_radius * 2.4),
                max(cap_width * 1.2, pin_radius * 1.0),
                max(rod_radius * 2.2, pin_radius * 1.1),
                rod_material or material,
            )
            barrel_group = [barrel] + list(caps.objects) + list(base_clevis.objects)
            rod_group = [rod] + list(rod_clevis.objects)
            for obj in barrel_group:
                obj["bal_assembly_name"] = self.name
                obj["bal_actuator_name"] = key
                obj["bal_actuator_role"] = "barrel"
            for obj in rod_group:
                obj["bal_assembly_name"] = self.name
                obj["bal_actuator_name"] = key
                obj["bal_actuator_role"] = "rod"
            for obj in barrel_group:
                parent_preserving_world(obj, comp_a.root)
            for obj in rod_group:
                parent_preserving_world(obj, comp_b.root)
            base_frame = frame_matrix(base, direction, (0, 0, 1))
            rod_frame = frame_matrix(rod_end, direction, (0, 0, 1))
            barrel_locals = [(obj, base_frame.inverted() @ obj.matrix_world) for obj in barrel_group]
            rod_locals = [(obj, rod_frame.inverted() @ obj.matrix_world) for obj in rod_group]
            actuator = Actuator(
                key,
                component_a,
                attachment_a,
                component_b,
                attachment_b,
                barrel_length,
                rod_length,
                stroke,
                min_engagement,
                barrel_radius,
                rod_radius,
                barrel,
                rod,
                barrel_group,
                rod_group,
                barrel_locals,
                rod_locals,
            )
            self.actuators[key] = actuator
            self.update_actuator(key)
            return actuator
        except Exception:
            self.actuators.pop(key, None)
            for obj in set(bpy.data.objects) - before_objects:
                try:
                    bpy.data.objects.remove(obj, do_unlink=True)
                except RuntimeError:
                    pass
            raise

    def update_actuator(self, name: str) -> dict[str, float]:
        """Recompute one actuator from its two current attachment frames."""
        actuator = self.actuators[name]
        base_frame = self.attachment_world(actuator.component_a, actuator.attachment_a)
        rod_frame = self.attachment_world(actuator.component_b, actuator.attachment_b)
        base = Vector(base_frame.origin)
        rod_end = Vector(rod_frame.origin)
        delta = rod_end - base
        distance = delta.length
        if distance <= 1e-9:
            raise ValueError(f"actuator {name!r} mount points are coincident")
        direction = delta / distance
        tolerance = max(1e-6, actuator.barrel_length * 1e-5)
        extension = distance - actuator.barrel_length
        if extension < -tolerance or extension > actuator.stroke + tolerance:
            raise ValueError(
                f"actuator {name!r} mount distance {distance:.6f} m is outside "
                f"[{actuator.barrel_length:.6f}, {actuator.barrel_length + actuator.stroke:.6f}] m"
            )
        engagement = actuator.barrel_length + actuator.rod_length - distance
        if engagement < actuator.min_engagement - tolerance:
            raise ValueError(
                f"actuator {name!r} engagement {engagement:.6f} m is below "
                f"minimum {actuator.min_engagement:.6f} m"
            )
        new_base = frame_matrix(base, direction, (0, 0, 1))
        new_rod = frame_matrix(rod_end, direction, (0, 0, 1))
        for obj, local in actuator.barrel_locals:
            obj.matrix_world = new_base @ local
        for obj, local in actuator.rod_locals:
            obj.matrix_world = new_rod @ local
        _ensure_update()
        return {
            "mount_distance_m": distance,
            "extension_m": extension,
            "engagement_m": engagement,
        }

    def refresh_actuators(self) -> None:
        """Update every actuator atomically; restore geometry if any is infeasible."""
        snapshot = self._snapshot()
        try:
            for name in self.actuators:
                self.update_actuator(name)
        except Exception:
            self._restore(snapshot)
            raise

    def measure_actuator(self, name: str) -> dict[str, float]:
        """Return current attachment-driven actuator measurements."""
        actuator = self.actuators[name]
        base = Vector(self.attachment_world(actuator.component_a, actuator.attachment_a).origin)
        rod_end = Vector(self.attachment_world(actuator.component_b, actuator.attachment_b).origin)
        distance = (rod_end - base).length
        return {
            "mount_distance_m": distance,
            "extension_m": distance - actuator.barrel_length,
            "engagement_m": actuator.barrel_length + actuator.rod_length - distance,
        }

    # -- persistence -----------------------------------------------------
    def to_manifest(self) -> dict:
        """Return the explicit portable connection and pose manifest."""
        _ensure_update()
        components = []
        for name, comp in self.components.items():
            components.append(
                {
                    "name": name,
                    "root": comp.root.name,
                    "parts": [part.name for part in comp.parts],
                    "stationary": bool(comp.stationary),
                    "rest_world": _matrix_values(comp.root.matrix_world),
                    "metadata": dict(comp.metadata),
                    "attachments": [
                        {
                            "name": attachment.name,
                            "local_matrix": _matrix_values(attachment.matrix),
                            "origin": list(attachment.origin),
                            "normal": list(attachment.normal),
                            "up_hint": list(attachment.up_hint),
                        }
                        for attachment in comp.attachments.values()
                    ],
                }
            )
        joints = [
            {
                "name": joint.name,
                "parent": joint.parent,
                "child": joint.child,
                "kind": joint.kind,
                "origin": list(joint.origin),
                "axis": list(joint.axis),
                "limits_degrees": list(joint.limits),
                "rest_local": _matrix_values(joint.rest_local),
                "angle_degrees": float(joint.angle),
                "marker": joint.marker.name if joint.marker is not None else None,
            }
            for joint in self.joints.values()
        ]
        mates = [
            {
                "name": mate.name,
                "source_component": mate.source_component,
                "source_attachment": mate.source_attachment,
                "target_component": mate.target_component,
                "target_attachment": mate.target_attachment,
                "offset_m": float(mate.offset_m),
                "twist_degrees": float(mate.twist_degrees),
            }
            for mate in self.mates
        ]
        actuators = [
            {
                "name": actuator.name,
                "component_a": actuator.component_a,
                "attachment_a": actuator.attachment_a,
                "component_b": actuator.component_b,
                "attachment_b": actuator.attachment_b,
                "barrel_length": float(actuator.barrel_length),
                "rod_length": float(actuator.rod_length),
                "stroke": float(actuator.stroke),
                "min_engagement": float(actuator.min_engagement),
                "barrel_radius": float(actuator.barrel_radius),
                "rod_radius": float(actuator.rod_radius),
                "barrel": actuator.barrel.name,
                "rod": actuator.rod.name,
                "barrel_group": [obj.name for obj in actuator.barrel_group],
                "rod_group": [obj.name for obj in actuator.rod_group],
                "barrel_locals": [
                    [obj.name, _matrix_values(local)] for obj, local in actuator.barrel_locals
                ],
                "rod_locals": [
                    [obj.name, _matrix_values(local)] for obj, local in actuator.rod_locals
                ],
            }
            for actuator in self.actuators.values()
        ]
        return {
            "schema": MANIFEST_SCHEMA,
            "assembly": self.name,
            "units": "meters",
            "frame_convention": "+Z outward mating normal, +Y up hint",
            "default_pose": self.default_pose,
            "poses": {name: dict(angles) for name, angles in self.poses.items()},
            "tolerances": dict(self.tolerances),
            "components": components,
            "joints": joints,
            "mates": mates,
            "actuators": actuators,
            "metadata": dict(self.metadata),
        }

    def save(self, path: str | Path | None = None) -> dict:
        """Store the manifest in a blend text datablock and optionally a file."""
        manifest = self.to_manifest()
        payload = json.dumps(manifest, indent=2) + "\n"
        text = bpy.data.texts.get(MANIFEST_TEXT)
        if text is None:
            text = bpy.data.texts.new(MANIFEST_TEXT)
        text.clear()
        text.write(payload)
        per_text = bpy.data.texts.get(f"{MANIFEST_TEXT}_{self.name}")
        if per_text is None:
            per_text = bpy.data.texts.new(f"{MANIFEST_TEXT}_{self.name}")
        per_text.clear()
        per_text.write(payload)
        for comp in self.components.values():
            comp.root["bal_manifest_text"] = MANIFEST_TEXT
        if path is not None:
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload)
        return manifest


def load_assembly(text_name: str = MANIFEST_TEXT):
    """Reconstruct a :class:`MechanicalAssembly` wrapper from a stored manifest.

    The scene objects are not rebuilt; the manifest is resolved against the
    existing saved blend.  This supports inspection and further pose updates in
    a separate Blender process without importing the builder.
    """
    text = bpy.data.texts.get(text_name)
    if text is None:
        raise KeyError(f"missing manifest text datablock: {text_name!r}")
    data = json.loads(text.as_string())
    if data.get("schema") != MANIFEST_SCHEMA:
        raise ValueError("unsupported assembly manifest schema")
    assembly = MechanicalAssembly(data["assembly"])
    assembly.default_pose = data.get("default_pose")
    assembly.poses = {name: dict(angles) for name, angles in data.get("poses", {}).items()}
    assembly.tolerances = dict(data.get("tolerances") or DEFAULT_TOLERANCES)
    assembly.metadata = dict(data.get("metadata") or {})
    for item in data.get("components", []):
        root = bpy.data.objects.get(item["root"])
        if root is None:
            raise ValueError(f"manifest component root is missing: {item['root']!r}")
        parts = []
        for part_name in item.get("parts", []):
            part = bpy.data.objects.get(part_name)
            if part is None:
                raise ValueError(f"manifest component part is missing: {part_name!r}")
            parts.append(part)
        comp = Component(
            item["name"],
            root,
            parts,
            {},
            bool(item.get("stationary", False)),
            dict(item.get("metadata") or {}),
        )
        for attachment in item.get("attachments", []):
            matrix = _matrix_from_values(attachment["local_matrix"], "attachment local_matrix")
            normal = (matrix.to_3x3() @ Vector((0, 0, 1))).normalized()
            up = (matrix.to_3x3() @ Vector((0, 1, 0))).normalized()
            comp.attachments[attachment["name"]] = Attachment(
                attachment["name"],
                item["name"],
                matrix,
                tuple(matrix.translation),
                tuple(normal),
                tuple(up),
            )
        assembly.components[item["name"]] = comp
    for item in data.get("mates", []):
        assembly.mates.append(
            Mate(
                item["name"],
                item["source_component"],
                item["source_attachment"],
                item["target_component"],
                item["target_attachment"],
                float(item["offset_m"]),
                float(item["twist_degrees"]),
            )
        )
    for item in data.get("joints", []):
        marker = bpy.data.objects.get(item.get("marker") or "")
        assembly.joints[item["name"]] = Joint(
            item["name"],
            item["parent"],
            item["child"],
            item["kind"],
            finite_vector(item["origin"], "origin"),
            _unit(item["axis"], "axis"),
            tuple(float(value) for value in item["limits_degrees"]),
            _matrix_from_values(item["rest_local"], "rest_local"),
            float(item["angle_degrees"]),
            marker,
        )
    for item in data.get("actuators", []):
        barrel = bpy.data.objects.get(item["barrel"])
        rod = bpy.data.objects.get(item["rod"])
        if barrel is None or rod is None:
            raise ValueError(f"manifest actuator geometry is missing: {item['name']!r}")
        barrel_group = [bpy.data.objects[name] for name in item.get("barrel_group", [])]
        rod_group = [bpy.data.objects[name] for name in item.get("rod_group", [])]
        base = Vector(assembly.attachment_world(item["component_a"], item["attachment_a"]).origin)
        rod_end = Vector(assembly.attachment_world(item["component_b"], item["attachment_b"]).origin)
        delta = rod_end - base
        if delta.length <= 1e-9:
            raise ValueError(f"actuator mount points are coincident: {item['name']!r}")
        direction = delta.normalized()
        base_frame = frame_matrix(base, direction, (0, 0, 1))
        rod_frame = frame_matrix(rod_end, direction, (0, 0, 1))
        barrel_locals = _manifest_locals(item, "barrel_locals")
        rod_locals = _manifest_locals(item, "rod_locals")
        if barrel_locals is None:
            barrel_locals = [(obj, base_frame.inverted() @ obj.matrix_world) for obj in barrel_group]
        if rod_locals is None:
            rod_locals = [(obj, rod_frame.inverted() @ obj.matrix_world) for obj in rod_group]
        assembly.actuators[item["name"]] = Actuator(
            item["name"],
            item["component_a"],
            item["attachment_a"],
            item["component_b"],
            item["attachment_b"],
            float(item["barrel_length"]),
            float(item["rod_length"]),
            float(item["stroke"]),
            float(item["min_engagement"]),
            float(item["barrel_radius"]),
            float(item["rod_radius"]),
            barrel,
            rod,
            barrel_group,
            rod_group,
            barrel_locals,
            rod_locals,
        )
    return assembly


__all__ = [
    "MANIFEST_SCHEMA",
    "MANIFEST_TEXT",
    "DEFAULT_TOLERANCES",
    "Attachment",
    "Component",
    "Mate",
    "Joint",
    "Actuator",
    "MechanicalAssembly",
    "parent_preserving_world",
    "load_assembly",
]
