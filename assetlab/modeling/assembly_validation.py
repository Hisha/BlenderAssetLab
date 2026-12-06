"""Independent validation of mechanical-assembly manifests and saved geometry.

This module deliberately does not import :mod:`assetlab.modeling.mechanical_assembly`.
It reads the explicit JSON manifest stored in the blend, resolves current
evaluated transforms, and measures real mesh landmarks.  A builder success flag
or a cached world coordinate cannot make a connection pass.

Reported hydraulic tolerances follow BAL-008: mount error <= 0.02 m and
barrel/rod axis error <= 1 degree.  Other tolerances are explicit in the report.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Sequence

import bpy
from mathutils import Matrix, Vector

from references import validation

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
    "motion_translation_m": 0.01,
    "motion_angle_degrees": 0.01,
}


def _matrix(values: Sequence[float], label: str) -> Matrix:
    if len(values) != 16:
        raise ValueError(f"{label} must contain 16 matrix values")
    return Matrix([list(values[0:4]), list(values[4:8]), list(values[8:12]), list(values[12:16])])


def _frame_matrix(origin, z_axis, up_hint=(0, 0, 1)) -> Matrix:
    """Reproduce the documented local +Z attachment/actuator frame."""
    origin_v = _vector(origin, "frame origin")
    z = _vector(z_axis, "frame z_axis")
    if z.length <= 1e-12:
        raise ValueError("frame z_axis must be non-zero")
    z.normalize()
    hint = _vector(up_hint, "frame up_hint")
    if hint.length <= 1e-12:
        raise ValueError("frame up_hint must be non-zero")
    hint.normalize()
    if abs(z.dot(hint)) > 0.999:
        choices = (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)))
        hint = min(choices, key=lambda axis: abs(z.dot(axis)))
    x = hint.cross(z).normalized()
    y = z.cross(x).normalized()
    return Matrix(
        (
            (x.x, y.x, z.x, origin_v.x),
            (x.y, y.y, z.y, origin_v.y),
            (x.z, y.z, z.z, origin_v.z),
            (0.0, 0.0, 0.0, 1.0),
        )
    )


def _vector(values, label: str) -> Vector:
    vector = Vector(values)
    if len(vector) != 3 or not all(math.isfinite(float(value)) for value in vector):
        raise ValueError(f"{label} must contain three finite components")
    return vector


def _angle_between(first: Vector, second: Vector) -> float:
    if first.length <= 1e-12 or second.length <= 1e-12:
        raise ValueError("axis angle requires two non-zero vectors")
    return math.degrees(first.normalized().angle(second.normalized()))


def _rotation_error_degrees(first: Matrix, second: Matrix) -> float:
    delta = first.to_3x3().transposed() @ second.to_3x3()
    angle = math.degrees(delta.to_quaternion().angle)
    return min(angle, 360.0 - angle)


def read_manifest(text_name: str = MANIFEST_TEXT, path: str | Path | None = None) -> dict:
    """Read a manifest from a blend text datablock or an explicit JSON file."""
    if path is not None:
        data = json.loads(Path(path).read_text())
    else:
        text = bpy.data.texts.get(text_name)
        if text is None:
            raise KeyError(f"missing manifest text datablock: {text_name!r}")
        data = json.loads(text.as_string())
    if data.get("schema") != MANIFEST_SCHEMA:
        raise ValueError(f"unsupported manifest schema: {data.get('schema')!r}")
    return data


def _component_map(manifest: dict) -> dict[str, dict]:
    return {item["name"]: item for item in manifest.get("components", [])}


def _attachment_map(component: dict) -> dict[str, dict]:
    return {item["name"]: item for item in component.get("attachments", [])}


def _require_object(name: str, label: str) -> bpy.types.Object:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise KeyError(f"missing {label}: {name!r}")
    return obj


def _resolve_attachment(components: dict[str, dict], component: str, attachment: str) -> Matrix:
    if component not in components:
        raise KeyError(f"missing component: {component!r}")
    comp = components[component]
    attachments = _attachment_map(comp)
    if attachment not in attachments:
        raise KeyError(f"missing attachment {attachment!r} on component {component!r}")
    root = _require_object(comp["root"], "component root")
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    world = root.evaluated_get(depsgraph).matrix_world.copy()
    return world @ _matrix(attachments[attachment]["local_matrix"], "attachment local_matrix")


def _joint_order(manifest: dict) -> list[dict]:
    joints = list(manifest.get("joints", []))
    by_child = {item["child"]: item for item in joints}
    depths: dict[str, int] = {}

    def depth(component: str) -> int:
        if component in depths:
            return depths[component]
        joint = by_child.get(component)
        depths[component] = 0 if joint is None else depth(joint["parent"]) + 1
        return depths[component]

    return sorted(joints, key=lambda item: depth(item["child"]))


def _pose_angles(manifest: dict, pose) -> tuple[str, dict[str, float]]:
    if pose is None:
        return "current", {item["name"]: float(item.get("angle_degrees", 0.0)) for item in manifest.get("joints", [])}
    poses = manifest.get("poses", {})
    if isinstance(pose, str):
        if pose not in poses:
            raise KeyError(f"unknown pose in manifest: {pose!r}")
        return pose, {name: float(value) for name, value in poses[pose].items()}
    if isinstance(pose, dict):
        angles = {item["name"]: float(item.get("angle_degrees", 0.0)) for item in manifest.get("joints", [])}
        angles.update({name: float(value) for name, value in pose.items()})
        return "explicit", angles
    raise TypeError("pose must be None, a pose name or a joint-angle mapping")


def _apply_pose(manifest: dict, angles: dict[str, float]) -> None:
    components = _component_map(manifest)
    joints = _joint_order(manifest)
    known = {item["name"] for item in joints}
    unknown = sorted(set(angles) - known)
    if unknown:
        raise KeyError("unknown joints in pose: {}".format(", ".join(unknown)))
    for joint in joints:
        parent = _require_object(components[joint["parent"]]["root"], "parent root")
        child = _require_object(components[joint["child"]]["root"], "child root")
        bpy.context.view_layer.update()
        parent_world = parent.matrix_world.copy()
        origin = _vector(joint["origin"], "joint origin")
        axis = _vector(joint["axis"], "joint axis")
        if axis.length <= 1e-12:
            raise ValueError(f"joint {joint['name']!r} axis is zero")
        axis.normalize()
        angle = float(angles.get(joint["name"], joint.get("angle_degrees", 0.0)))
        if joint.get("kind") == "FIXED" and abs(angle) > 1e-9:
            raise ValueError(f"fixed joint {joint['name']!r} cannot rotate")
        limits = joint.get("limits_degrees") or [0.0, 0.0]
        if joint.get("kind") != "FIXED" and not float(limits[0]) <= angle <= float(limits[1]):
            raise ValueError(f"joint {joint['name']!r} angle {angle} is outside limits {limits}")
        pivot = Matrix.Translation(origin)
        world = (
            parent_world
            @ pivot
            @ Matrix.Rotation(math.radians(angle), 4, axis)
            @ pivot.inverted()
            @ _matrix(joint["rest_local"], "joint rest_local")
        )
        child.matrix_world = world
        bpy.context.view_layer.update()
    _apply_actuator_geometry(manifest)


def _apply_actuator_geometry(manifest: dict) -> None:
    """Move actuator parts by their stored frame-local physical definitions.

    The manifest stores each barrel/rod part relative to the current mount line.
    Re-applying those definitions after a pose change keeps physical lengths
    fixed without importing the builder or regenerating geometry.
    """
    components = _component_map(manifest)
    for actuator in manifest.get("actuators", []):
        try:
            base = _resolve_attachment(
                components, actuator["component_a"], actuator["attachment_a"]
            ).translation
            rod_end = _resolve_attachment(
                components, actuator["component_b"], actuator["attachment_b"]
            ).translation
        except Exception:
            # Existence failures are reported by the explicit actuator checks.
            continue
        delta = rod_end - base
        if delta.length <= 1e-12:
            continue
        direction = delta / delta.length
        base_frame = _frame_matrix(base, direction)
        rod_frame = _frame_matrix(rod_end, direction)
        for key, frame in (("barrel_locals", base_frame), ("rod_locals", rod_frame)):
            for entry in actuator.get(key, []):
                if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                    continue
                obj = bpy.data.objects.get(entry[0])
                if obj is not None:
                    obj.matrix_world = frame @ _matrix(entry[1], f"actuator {key}")
    bpy.context.view_layer.update()


def _scene_snapshot(manifest: dict) -> dict[str, Matrix]:
    """Snapshot every object transform that pose validation may change."""
    result = {}
    for comp in manifest.get("components", []):
        root = bpy.data.objects.get(comp["root"])
        if root is not None:
            result[comp["root"]] = root.matrix_world.copy()
    for actuator in manifest.get("actuators", []):
        for key in ("barrel_group", "rod_group"):
            for name in actuator.get(key, []):
                obj = bpy.data.objects.get(name)
                if obj is not None:
                    result[name] = obj.matrix_world.copy()
    return result


def _restore_scene(snapshot: dict[str, Matrix]) -> None:
    for name, world in snapshot.items():
        obj = bpy.data.objects.get(name)
        if obj is not None:
            obj.matrix_world = world
    bpy.context.view_layer.update()


# Retained aliases for callers of the initial BAL-008 API.
_root_snapshot = _scene_snapshot
_restore_roots = _restore_scene


def _mesh_axis_endpoints(obj: bpy.types.Object) -> tuple[Vector, Vector]:
    """Return the object-local +Z extent endpoints of an evaluated mesh."""
    if obj.type != "MESH":
        raise ValueError(f"object {obj.name!r} is not a mesh")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        if not mesh.vertices:
            raise ValueError(f"object {obj.name!r} has no vertices")
        zs = [float(vertex.co.z) for vertex in mesh.vertices]
        low, high = min(zs), max(zs)
    finally:
        evaluated.to_mesh_clear()
    return obj.matrix_world @ Vector((0.0, 0.0, low)), obj.matrix_world @ Vector((0.0, 0.0, high))


class _Report:
    def __init__(self, tolerances: dict[str, float]):
        self.tolerances = tolerances
        self.checks: list[dict] = []
        self.measurements: dict = {}
        self.failures: list[dict] = []

    def record(self, check_id: str, passed: bool, measured, expected, reason: str = "") -> bool:
        status = "PASS" if passed else "FAIL"
        entry = {
            "id": check_id,
            "status": status,
            "measured": measured,
            "expected": expected,
        }
        if not passed:
            entry["reason"] = reason or "check failed"
            self.failures.append(
                {
                    "id": check_id,
                    "measured": measured,
                    "expected": expected,
                    "reason": reason or "check failed",
                }
            )
        self.checks.append(entry)
        return passed

    def measure(self, key: str, value) -> None:
        self.measurements[key] = value

    def result(self, pose: str) -> dict:
        failed = any(item["status"] == "FAIL" for item in self.checks)
        return {
            "schema": "blenderassetlab.assembly-validation.v1",
            "status": "PASS" if not failed and not self.failures else "FAIL",
            "pose": pose,
            "tolerances": dict(self.tolerances),
            "checks": self.checks,
            "measurements": self.measurements,
            "failures": self.failures,
        }


def validate_assembly(
    manifest: dict,
    pose=None,
    *,
    tolerances: dict | None = None,
    check_geometry: bool = True,
    restore: bool = True,
) -> dict:
    """Validate the incoming saved state and, optionally, a generated pose.

    With ``pose=None`` this is read-only saved-state acceptance. With a named
    pose or angle mapping, the incoming state is validated first, then the
    requested pose is generated and validated by :func:`validate_pose_transition`.
    The historical named-pose entry point therefore remains available, but a
    pose can no longer repair an invalid saved assembly and make acceptance pass.
    """
    tol = dict(DEFAULT_TOLERANCES)
    tol.update(dict((tolerances or manifest.get("tolerances") or {})))
    saved = validate_saved_assembly(manifest, tolerances=tol, check_geometry=check_geometry)
    if pose is None:
        saved["validation_mode"] = "saved_state_read_only"
        return saved

    transition = validate_pose_transition(
        manifest,
        pose,
        tolerances=tol,
        check_geometry=check_geometry,
        restore=restore,
    )
    combined = _Report(tol)
    for scope, subreport in (("saved_state", saved), ("pose_transition", transition)):
        for item in subreport["checks"]:
            scoped = dict(item)
            scoped["scope"] = scope
            combined.checks.append(scoped)
        for item in subreport["failures"]:
            scoped = dict(item)
            scoped["scope"] = scope
            combined.failures.append(scoped)
        combined.measurements.update(subreport["measurements"])
        combined.measurements[scope] = subreport["measurements"]
    result = combined.result(transition["pose"])
    result.update(
        {
            "validation_mode": "saved_state_and_pose_transition",
            "saved_state": saved,
            "pose_transition": transition,
        }
    )
    return result


def validate_saved_assembly(
    manifest: dict,
    *,
    tolerances: dict | None = None,
    check_geometry: bool = True,
) -> dict:
    """Read-only acceptance of the actual incoming scene state.

    No pose is applied, no parenting or object transform is changed, and neither
    mesh data nor manifest data is edited. This is the acceptance function to use
    immediately after opening a saved asset.
    """
    tol = dict(DEFAULT_TOLERANCES)
    tol.update(dict((tolerances or manifest.get("tolerances") or {})))
    report = _Report(tol)
    components = _component_map(manifest)
    angles = {
        item["name"]: float(item.get("angle_degrees", 0.0))
        for item in manifest.get("joints", [])
        if "name" in item
    }
    _validate_manifest_structure(manifest, components, report)
    _validate_mates(manifest, components, report)
    _validate_components(manifest, components, report)
    _validate_joints(manifest, components, report, angles)
    _validate_actuators(manifest, components, report)
    if check_geometry:
        _validate_geometry(components, report)
    result = report.result("saved_state")
    result["validation_mode"] = "saved_state_read_only"
    return result


def validate_pose_transition(
    manifest: dict,
    pose,
    *,
    tolerances: dict | None = None,
    check_geometry: bool = True,
    restore: bool = True,
) -> dict:
    """Generate and validate a declared pose, restoring incoming transforms.

    This function validates generated pose geometry, not saved-state acceptance.
    Use :func:`validate_saved_assembly` first when accepting an existing asset.
    """
    tol = dict(DEFAULT_TOLERANCES)
    tol.update(dict((tolerances or manifest.get("tolerances") or {})))
    report = _Report(tol)
    components = _component_map(manifest)
    snapshot = _scene_snapshot(manifest)
    pose_name, angles = _pose_angles(manifest, pose)
    try:
        default_pose = manifest.get("default_pose")
        if default_pose:
            _, default_angles = _pose_angles(manifest, default_pose)
            _apply_pose(manifest, default_angles)
        _validate_mates(manifest, components, report)
        _apply_pose(manifest, angles)
        _validate_manifest_structure(manifest, components, report)
        _validate_components(manifest, components, report)
        _validate_joints(manifest, components, report, angles)
        _validate_actuators(manifest, components, report)
        if check_geometry:
            _validate_geometry(components, report)
    finally:
        if restore:
            _restore_scene(snapshot)
    result = report.result(pose_name)
    result["validation_mode"] = "pose_transition"
    return result


def _validate_manifest_structure(
    manifest: dict, components: dict[str, dict], report: _Report
) -> None:
    """Report malformed or omitted declared endpoints instead of skipping them."""
    component_items = manifest.get("components", [])
    component_names = [item.get("name") for item in component_items]
    report.record(
        "manifest:components_nonempty",
        bool(component_items),
        len(component_items),
        "at least one declared component",
        "assembly manifest contains no components",
    )
    report.record(
        "manifest:component_names_unique",
        len(component_names) == len(set(component_names)),
        component_names,
        "unique component names",
        "duplicate component names make manifest lookup ambiguous",
    )
    for key in ("joints", "mates", "actuators"):
        items = manifest.get(key, [])
        names = [item.get("name") for item in items]
        report.record(
            f"manifest:{key}_names_unique",
            len(names) == len(set(names)),
            names,
            "unique names",
            f"duplicate {key} records make connection coverage ambiguous",
        )

    joint_children = []
    for joint in manifest.get("joints", []):
        name = joint.get("name", "<unnamed>")
        parent, child = joint.get("parent"), joint.get("child")
        valid = (
            parent in components
            and child in components
            and parent != child
        )
        report.record(
            f"joint:{name}:components_declared",
            valid,
            {"parent": parent, "child": child},
            "two distinct declared components",
            "joint endpoint is missing or self-connected",
        )
        if child is not None:
            joint_children.append(child)
    report.record(
        "manifest:joint_child_unique",
        len(joint_children) == len(set(joint_children)),
        joint_children,
        "at most one parent joint per child component",
        "a component has multiple declared joint parents",
    )

    # New assembly builders tag their roots/markers/actuator parts. When tags
    # are available, compare scene inventory to records so deleting a complete
    # manifest record cannot silently erase a required connection. Older BAL-008
    # files remain valid and are explicitly marked as lacking inventory evidence.
    assembly_name = manifest.get("assembly")
    tagged_roots = {
        obj.name
        for obj in bpy.data.objects
        if obj.get("bal_assembly_name") == assembly_name
        and obj.get("bal_component_name") is not None
    }
    if tagged_roots:
        declared_roots = {item.get("root") for item in component_items}
        report.record(
            "inventory:component_roots",
            tagged_roots == declared_roots,
            {"scene": sorted(tagged_roots), "manifest": sorted(declared_roots)},
            "matching tagged component roots",
            "tagged component root is missing from or extra to the manifest",
        )
    tagged_joints = {
        str(obj.get("bal_joint_name"))
        for obj in bpy.data.objects
        if obj.get("bal_assembly_name") == assembly_name
        and obj.get("bal_joint_name") is not None
    }
    if tagged_joints:
        declared_joints = {item.get("name") for item in manifest.get("joints", [])}
        report.record(
            "inventory:joints",
            tagged_joints == declared_joints,
            {"scene": sorted(tagged_joints), "manifest": sorted(declared_joints)},
            "matching tagged joint records",
            "tagged joint marker is missing from or extra to the manifest",
        )
    tagged_mates = set()
    for obj in bpy.data.objects:
        if obj.get("bal_assembly_name") != assembly_name:
            continue
        encoded = obj.get("bal_mate_names")
        if encoded:
            try:
                tagged_mates.update(json.loads(str(encoded)))
            except Exception:
                report.record(
                    f"inventory:mate_metadata:{obj.name}",
                    False,
                    str(encoded),
                    "valid JSON mate-name list",
                    "component mate inventory metadata is malformed",
                )
    if tagged_mates:
        declared_mates = {item.get("name") for item in manifest.get("mates", [])}
        report.record(
            "inventory:mates",
            tagged_mates == declared_mates,
            {"scene": sorted(tagged_mates), "manifest": sorted(declared_mates)},
            "matching tagged mate records",
            "tagged mate is missing from or extra to the manifest",
        )
    tagged_actuators = {
        str(obj.get("bal_actuator_name"))
        for obj in bpy.data.objects
        if obj.get("bal_assembly_name") == assembly_name
        and obj.get("bal_actuator_name") is not None
    }
    if tagged_actuators:
        declared_actuators = {item.get("name") for item in manifest.get("actuators", [])}
        report.record(
            "inventory:actuators",
            tagged_actuators == declared_actuators,
            {"scene": sorted(tagged_actuators), "manifest": sorted(declared_actuators)},
            "matching tagged actuator records",
            "tagged actuator is missing from or extra to the manifest",
        )


def _validate_components(manifest: dict, components: dict[str, dict], report: _Report) -> None:
    for name, comp in components.items():
        root = bpy.data.objects.get(comp["root"])
        report.record(f"component:{name}:root_exists", root is not None, comp["root"], "existing object")
        if root is None:
            continue
        for part_name in comp.get("parts", []):
            part = bpy.data.objects.get(part_name)
            report.record(f"component:{name}:part_exists:{part_name}", part is not None, part_name, "existing object")
            if part is None:
                continue
            actual_parent = part.parent.name if part.parent else None
            report.record(
                f"component:{name}:part_parent:{part_name}",
                part.parent == root,
                actual_parent,
                comp["root"],
                "part is not directly parented to its component root",
            )
        for attachment in comp.get("attachments", []):
            try:
                matrix = _matrix(attachment["local_matrix"], "attachment local_matrix")
                basis = matrix.to_3x3()
                det = basis.determinant()
                norms = [basis.col[i].length for i in range(3)]
                orthonormal = all(abs(value - 1.0) <= 1e-5 for value in norms) and abs(det - 1.0) <= 1e-5
                report.record(
                    f"component:{name}:attachment:{attachment['name']}:orthonormal",
                    orthonormal,
                    {"determinant": det, "column_norms": norms},
                    "right-handed orthonormal basis",
                )
                normal = (basis @ Vector((0, 0, 1))).normalized()
                stored_normal = _vector(attachment.get("normal", (0, 0, 1)), "attachment normal")
                report.record(
                    f"component:{name}:attachment:{attachment['name']}:normal_consistent",
                    _angle_between(normal, stored_normal) <= report.tolerances["mating_angle_degrees"],
                    _angle_between(normal, stored_normal),
                    f"<={report.tolerances['mating_angle_degrees']} deg",
                )
            except Exception as error:
                report.record(
                    f"component:{name}:attachment:{attachment['name']}:valid",
                    False,
                    repr(error),
                    "finite orthonormal attachment",
                )
        if comp.get("stationary"):
            try:
                rest = _matrix(comp["rest_world"], "rest_world")
                position_error = (root.matrix_world.translation - rest.translation).length
                angle_error = _rotation_error_degrees(root.matrix_world, rest)
                report.record(
                    f"component:{name}:stationary_position",
                    position_error <= report.tolerances["stationary_root_m"],
                    position_error,
                    f"<={report.tolerances['stationary_root_m']} m",
                )
                report.record(
                    f"component:{name}:stationary_orientation",
                    angle_error <= report.tolerances["stationary_root_degrees"],
                    angle_error,
                    f"<={report.tolerances['stationary_root_degrees']} deg",
                )
                report.measure(f"component:{name}:stationary_error_m", position_error)
            except Exception as error:
                report.record(f"component:{name}:stationary", False, repr(error), "valid rest transform")


def _validate_joints(
    manifest: dict,
    components: dict[str, dict],
    report: _Report,
    angles: dict[str, float] | None = None,
) -> None:
    active_angles = dict(angles or {})
    for joint in manifest.get("joints", []):
        name = joint["name"]
        parent_name = joint["parent"]
        child_name = joint["child"]
        parent = bpy.data.objects.get(components.get(parent_name, {}).get("root", ""))
        child = bpy.data.objects.get(components.get(child_name, {}).get("root", ""))
        report.record(f"joint:{name}:components_exist", parent is not None and child is not None, [parent_name, child_name], "existing components")
        if parent is None or child is None:
            continue
        report.record(
            f"joint:{name}:child_parent",
            child.parent == parent,
            child.parent.name if child.parent else None,
            parent.name,
            "joint child root is not parented to the joint parent root",
        )
        try:
            origin = _vector(joint["origin"], "origin")
            axis = _vector(joint["axis"], "axis")
            axis.normalize()
            limits = [float(value) for value in joint["limits_degrees"]]
            report.record(f"joint:{name}:limits_increasing", limits[0] < limits[1] or joint.get("kind") == "FIXED", limits, "low < high")
            angle = float(active_angles.get(name, joint.get("angle_degrees", 0.0)))
            inside = joint.get("kind") == "FIXED" or limits[0] - 1e-9 <= angle <= limits[1] + 1e-9
            report.record(f"joint:{name}:angle_within_limits", inside, angle, limits)
            rest = _matrix(joint["rest_local"], "rest_local")
            bpy.context.view_layer.update()
            expected = (
                parent.matrix_world
                @ Matrix.Translation(origin)
                @ Matrix.Rotation(math.radians(angle), 4, axis)
                @ Matrix.Translation(origin).inverted()
                @ rest
            )
            position_error = (child.matrix_world.translation - expected.translation).length
            angle_error = _rotation_error_degrees(child.matrix_world, expected)
            report.record(
                f"joint:{name}:origin_consistent",
                position_error <= report.tolerances["joint_origin_m"],
                position_error,
                f"<={report.tolerances['joint_origin_m']} m",
            )
            report.record(
                f"joint:{name}:orientation_consistent",
                angle_error <= report.tolerances["joint_angle_degrees"],
                angle_error,
                f"<={report.tolerances['joint_angle_degrees']} deg",
            )
            report.measure(f"joint:{name}:origin_error_m", position_error)
            marker = bpy.data.objects.get(joint.get("marker") or "")
            if joint.get("marker"):
                report.record(f"joint:{name}:marker_exists", marker is not None, joint.get("marker"), "existing marker")
            if marker is not None:
                report.record(
                    f"joint:{name}:marker_parent",
                    marker.parent == parent,
                    marker.parent.name if marker.parent else None,
                    parent.name,
                )
                expected_origin = parent.matrix_world @ origin
                marker_error = (marker.matrix_world.translation - expected_origin).length
                report.record(
                    f"joint:{name}:marker_origin",
                    marker_error <= report.tolerances["joint_origin_m"],
                    marker_error,
                    f"<={report.tolerances['joint_origin_m']} m",
                )
                marker_axis = (marker.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
                expected_axis = (parent.matrix_world.to_3x3() @ axis).normalized()
                axis_error = _angle_between(marker_axis, expected_axis)
                report.record(
                    f"joint:{name}:marker_axis",
                    axis_error <= report.tolerances["joint_angle_degrees"],
                    axis_error,
                    f"<={report.tolerances['joint_angle_degrees']} deg",
                )
                report.measure(f"joint:{name}:marker_origin_error_m", marker_error)
        except Exception as error:
            report.record(f"joint:{name}:metadata_valid", False, repr(error), "valid joint metadata")


def _validate_mates(manifest: dict, components: dict[str, dict], report: _Report) -> None:
    for mate in manifest.get("mates", []):
        name = mate["name"]
        try:
            source = _resolve_attachment(components, mate["source_component"], mate["source_attachment"])
            target = _resolve_attachment(components, mate["target_component"], mate["target_attachment"])
            expected = (
                target
                @ Matrix.Translation((0.0, 0.0, float(mate.get("offset_m", 0.0))))
                @ Matrix.Rotation(math.radians(float(mate.get("twist_degrees", 0.0))), 4, "Z")
            )
            position_error = (source.translation - expected.translation).length
            angle_error = _rotation_error_degrees(source, expected)
            report.record(
                f"mate:{name}:separation",
                position_error <= report.tolerances["mating_position_m"],
                position_error,
                f"<={report.tolerances['mating_position_m']} m",
                "mated attachment separation exceeds tolerance",
            )
            report.record(
                f"mate:{name}:orientation",
                angle_error <= report.tolerances["mating_angle_degrees"],
                angle_error,
                f"<={report.tolerances['mating_angle_degrees']} deg",
                "mated attachment orientation exceeds tolerance",
            )
            report.measure(f"mate:{name}:separation_error_m", position_error)
            report.measure(f"mate:{name}:orientation_error_deg", angle_error)
        except Exception as error:
            report.record(f"mate:{name}:exists", False, repr(error), "existing components and attachments")


def _validate_actuators(manifest: dict, components: dict[str, dict], report: _Report) -> None:
    for actuator in manifest.get("actuators", []):
        name = actuator["name"]
        try:
            base = _resolve_attachment(components, actuator["component_a"], actuator["attachment_a"]).translation
            rod_end = _resolve_attachment(components, actuator["component_b"], actuator["attachment_b"]).translation
        except Exception as error:
            report.record(f"actuator:{name}:attachments", False, repr(error), "both named attachment frames")
            continue
        distance = (rod_end - base).length
        report.measure(f"actuator:{name}:mount_distance_m", distance)
        if distance <= 1e-9:
            report.record(f"actuator:{name}:mounts_distinct", False, distance, "> 0 m", "coincident actuator mounts")
            continue
        direction = (rod_end - base) / distance
        barrel = bpy.data.objects.get(actuator.get("barrel", ""))
        rod = bpy.data.objects.get(actuator.get("rod", ""))
        report.record(f"actuator:{name}:barrel_exists", barrel is not None, actuator.get("barrel"), "existing barrel mesh")
        report.record(f"actuator:{name}:rod_exists", rod is not None, actuator.get("rod"), "existing rod mesh")
        barrel_group = actuator.get("barrel_group", [])
        rod_group = actuator.get("rod_group", [])
        report.record(
            f"actuator:{name}:barrel_in_group",
            actuator.get("barrel") in barrel_group,
            actuator.get("barrel"),
            "barrel listed in barrel_group",
            "required barrel is omitted from its actuator group",
        )
        report.record(
            f"actuator:{name}:rod_in_group",
            actuator.get("rod") in rod_group,
            actuator.get("rod"),
            "rod listed in rod_group",
            "required rod is omitted from its actuator group",
        )
        if barrel is None or rod is None:
            continue
        try:
            barrel_low, barrel_high = _mesh_axis_endpoints(barrel)
            rod_low, rod_high = _mesh_axis_endpoints(rod)
        except Exception as error:
            report.record(f"actuator:{name}:geometry_landmarks", False, repr(error), "evaluated mesh endpoints")
            continue
        # Orient each object's local +Z extent along the current mount direction.
        if (barrel_high - barrel_low).dot(direction) < 0:
            barrel_low, barrel_high = barrel_high, barrel_low
        if (rod_high - rod_low).dot(direction) < 0:
            rod_low, rod_high = rod_high, rod_low
        barrel_axis = (barrel_high - barrel_low).normalized()
        rod_axis = (rod_high - rod_low).normalized()
        barrel_length = (barrel_high - barrel_low).length
        rod_length = (rod_high - rod_low).length
        base_error = (barrel_low - base).length
        rod_error = (rod_high - rod_end).length
        barrel_axis_error = _angle_between(barrel_axis, direction)
        rod_axis_error = _angle_between(rod_axis, direction)
        engagement = (barrel_high - rod_low).dot(direction)
        extension = distance - float(actuator["barrel_length"])
        stroke = float(actuator["stroke"])
        min_engagement = float(actuator.get("min_engagement", 0.0))
        length_tol = report.tolerances["hydraulic_length_m"]
        report.measure(f"actuator:{name}:base_mount_error_m", base_error)
        report.measure(f"actuator:{name}:rod_mount_error_m", rod_error)
        report.measure(f"actuator:{name}:barrel_axis_error_deg", barrel_axis_error)
        report.measure(f"actuator:{name}:rod_axis_error_deg", rod_axis_error)
        report.measure(f"actuator:{name}:engagement_m", engagement)
        report.measure(f"actuator:{name}:extension_m", extension)
        report.measure(f"actuator:{name}:barrel_length_m", barrel_length)
        report.measure(f"actuator:{name}:rod_length_m", rod_length)
        report.record(
            f"actuator:{name}:base_mount",
            base_error <= report.tolerances["hydraulic_mount_m"],
            base_error,
            f"<={report.tolerances['hydraulic_mount_m']} m",
            "barrel base is detached from its named mount",
        )
        report.record(
            f"actuator:{name}:rod_mount",
            rod_error <= report.tolerances["hydraulic_mount_m"],
            rod_error,
            f"<={report.tolerances['hydraulic_mount_m']} m",
            "rod end is detached from its named mount",
        )
        report.record(
            f"actuator:{name}:barrel_axis",
            barrel_axis_error <= report.tolerances["hydraulic_axis_degrees"],
            barrel_axis_error,
            f"<={report.tolerances['hydraulic_axis_degrees']} deg",
            "barrel axis is not aligned with the two mounts",
        )
        report.record(
            f"actuator:{name}:rod_axis",
            rod_axis_error <= report.tolerances["hydraulic_axis_degrees"],
            rod_axis_error,
            f"<={report.tolerances['hydraulic_axis_degrees']} deg",
            "rod axis is not aligned with the barrel/mount axis",
        )
        report.record(
            f"actuator:{name}:barrel_length",
            abs(barrel_length - float(actuator["barrel_length"])) <= length_tol,
            barrel_length,
            f"{float(actuator['barrel_length'])} +/- {length_tol} m",
            "physical barrel length changed",
        )
        report.record(
            f"actuator:{name}:rod_length",
            abs(rod_length - float(actuator["rod_length"])) <= length_tol,
            rod_length,
            f"{float(actuator['rod_length'])} +/- {length_tol} m",
            "physical rod length changed",
        )
        report.record(
            f"actuator:{name}:stroke",
            -1e-5 <= extension <= stroke + 1e-5,
            extension,
            f"[0, {stroke}] m",
            "mount distance is outside the declared stroke",
        )
        report.record(
            f"actuator:{name}:engagement",
            engagement > 0.0 and engagement >= min_engagement - 1e-5,
            engagement,
            f">= {min_engagement} m and > 0",
            "rod engagement is insufficient or negative",
        )
        # Group hierarchy must reflect which component the actuator moves with.
        comp_a = components.get(actuator["component_a"])
        comp_b = components.get(actuator["component_b"])
        for group_name, expected_root, label in (
            ("barrel_group", comp_a, "barrel"),
            ("rod_group", comp_b, "rod"),
        ):
            root = bpy.data.objects.get(expected_root["root"]) if expected_root else None
            for obj_name in actuator.get(group_name, []):
                obj = bpy.data.objects.get(obj_name)
                report.record(
                    f"actuator:{name}:{label}_group_exists:{obj_name}",
                    obj is not None,
                    obj_name,
                    "existing object",
                )
                if obj is not None and root is not None:
                    report.record(
                        f"actuator:{name}:{label}_group_parent:{obj_name}",
                        obj.parent == root,
                        obj.parent.name if obj.parent else None,
                        root.name,
                    )
                if obj is not None and obj.type == "MESH":
                    result = validation.validate_mesh(obj, closed_solid=True)
                    volume = result.get("statistics", {}).get("volume", {}).get("world_signed_volume")
                    report.record(
                        f"actuator:{name}:{label}_group_solid:{obj_name}",
                        result.get("status") == "PASS" and volume is not None and volume > 0.0,
                        {"status": result.get("status"), "signed_volume": volume},
                        "PASS with positive signed volume",
                        "actuator part is non-finite, degenerate, non-manifold or inverted",
                    )


def _validate_geometry(components: dict[str, dict], report: _Report) -> None:
    for name, comp in components.items():
        for part_name in comp.get("parts", []):
            obj = bpy.data.objects.get(part_name)
            if obj is None:
                continue
            if obj.type != "MESH":
                report.record(
                    f"geometry:{name}:{part_name}:mesh",
                    False,
                    obj.type,
                    "MESH",
                    "manifest part is not a mesh",
                )
                continue
            result = validation.validate_mesh(obj, closed_solid=True)
            volume = result.get("statistics", {}).get("volume", {}).get("world_signed_volume")
            passed = (
                result.get("status") == "PASS"
                and volume is not None
                and volume > 0.0
            )
            report.record(
                f"geometry:{name}:{part_name}:closed_solid",
                passed,
                {"status": result.get("status"), "signed_volume": volume},
                "PASS with positive signed volume",
                "evaluated part is non-finite, degenerate, non-manifold or inverted",
            )
            report.measure(f"geometry:{name}:{part_name}:signed_volume", volume)


def validate_motion(manifest: dict, before_pose, after_pose, *, restore: bool = True) -> dict:
    """Validate stationary roots and descendant movement between two poses."""
    tol = dict(DEFAULT_TOLERANCES)
    tol.update(dict(manifest.get("tolerances") or {}))
    report = _Report(tol)
    components = _component_map(manifest)
    joints = list(manifest.get("joints", []))
    _, before_angles = _pose_angles(manifest, before_pose)
    _, after_angles = _pose_angles(manifest, after_pose)
    snapshot = _root_snapshot(manifest)
    child_joint = {joint["child"]: joint for joint in joints}
    descendants: dict[str, list[str]] = {name: [] for name in components}
    for name in components:
        current = name
        seen = set()
        while current in child_joint and current not in seen:
            seen.add(current)
            current = child_joint[current]["parent"]
            descendants[current].append(name)
    try:
        _apply_pose(manifest, before_angles)
        before_world = {
            name: bpy.data.objects[comp["root"]].matrix_world.copy() for name, comp in components.items()
        }
        _apply_pose(manifest, after_angles)
        after_world = {
            name: bpy.data.objects[comp["root"]].matrix_world.copy() for name, comp in components.items()
        }
        for name, comp in components.items():
            if comp.get("stationary"):
                rest = _matrix(comp["rest_world"], "rest_world")
                error = (after_world[name].translation - rest.translation).length
                report.record(
                    f"motion:{name}:root_stationary",
                    error <= tol["stationary_root_m"],
                    error,
                    f"<={tol['stationary_root_m']} m",
                    "stationary root moved between poses",
                )
        for joint in joints:
            delta = abs(after_angles.get(joint["name"], 0.0) - before_angles.get(joint["name"], 0.0))
            if delta < 1.0:
                continue
            targets = [joint["child"]] + descendants.get(joint["child"], [])
            for descendant in targets:
                first = before_world[descendant]
                second = after_world[descendant]
                translation = (second.translation - first.translation).length
                rotation = _rotation_error_degrees(second, first)
                moved = (
                    translation > tol["motion_translation_m"]
                    or rotation > tol["motion_angle_degrees"]
                )
                report.record(
                    f"motion:{joint['name']}:{descendant}:moved",
                    moved,
                    {"translation_m": translation, "rotation_deg": rotation},
                    f"> {tol['motion_translation_m']} m or > {tol['motion_angle_degrees']} deg",
                    "declared joint motion did not move this descendant",
                )
    finally:
        if restore:
            _restore_roots(snapshot)
    return report.result(f"{before_pose}->{after_pose}")


__all__ = [
    "MANIFEST_SCHEMA",
    "MANIFEST_TEXT",
    "DEFAULT_TOLERANCES",
    "read_manifest",
    "validate_assembly",
    "validate_saved_assembly",
    "validate_pose_transition",
    "validate_motion",
]
