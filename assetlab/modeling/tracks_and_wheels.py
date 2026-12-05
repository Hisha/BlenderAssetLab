"""Editable visual tracks, wheels and suspension components.

All dimensions are metres.  Wheel axes and track-plane directions are explicit
world vectors.  Track links are pitch-spaced visual layout geometry: they are
not a dynamic, contact-solved or engineering-certified track mechanism.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

import bpy
from mathutils import Matrix, Vector

from references import primitives

from . import mechanical_components as mechanical
from ._core import (Assembly, assign_material, box_between, cylinder_between,
                    finite_vector, frame_matrix, integer, positive)


def _unit(value: Sequence[float], label: str) -> Vector:
    vector = finite_vector(value, label)
    if vector.length <= 1e-9:
        raise ValueError(f"{label} must be non-zero")
    return vector.normalized()


def _wheel_frame(center, axis) -> tuple[Vector, Vector, Matrix]:
    center_v = finite_vector(center, "center")
    axis_v = _unit(axis, "axis")
    return center_v, axis_v, frame_matrix(center_v, axis_v, (0, 0, 1))


def tire(name: str, center=(0, 0, 0), axis=(0, 1, 0), outer_radius: float = 0.45,
         width: float = 0.18, tread: str = "SMOOTH", tread_count: int = 20,
         tread_depth: float = 0.018, material=None) -> Assembly:
    """Create a toroidal tire and optional individually editable tread blocks.

    ``axis`` is the axle direction. ``tread`` is ``SMOOTH``, ``RIB`` or
    ``BLOCK``. RIB/BLOCK are deliberately visual approximations.
    """
    radius, width = positive(outer_radius, "outer_radius"), positive(width, "width")
    if width >= radius * 1.8:
        raise ValueError("width is too large for outer_radius")
    mode = str(tread).upper()
    if mode not in {"SMOOTH", "RIB", "BLOCK"}:
        raise ValueError("tread must be SMOOTH, RIB or BLOCK")
    count = integer(tread_count, "tread_count", 6)
    depth = positive(tread_depth, "tread_depth")
    if depth >= radius * 0.2:
        raise ValueError("tread_depth is too large")
    center_v, axis_v, frame = _wheel_frame(center, axis)
    minor = width * 0.5
    body = primitives.create_torus(name + "_Body", radius - minor, minor, max(32, count * 2), 12)
    body.matrix_world = frame
    assign_material(body, material)
    blocks = []
    if mode != "SMOOTH":
        block_width = width * (0.78 if mode == "BLOCK" else 0.9)
        block_length = min(math.tau * radius / count * 0.62, width * 0.55)
        for index in range(count):
            angle = math.tau * index / count
            radial_local = Vector((math.cos(angle), math.sin(angle), 0))
            tangent_local = Vector((-math.sin(angle), math.cos(angle), 0))
            point = frame @ (radial_local * (radius + depth * 0.45))
            radial = (frame.to_3x3() @ radial_local).normalized()
            tangent = (frame.to_3x3() @ tangent_local).normalized()
            # Preserve a right-handed basis even when the wheel frame rolls.
            tangent = radial.cross(axis_v).normalized()
            # Local X follows axle, Y follows tangent and Z follows radial.
            matrix = Matrix(((axis_v.x, tangent.x, radial.x, point.x),
                             (axis_v.y, tangent.y, radial.y, point.y),
                             (axis_v.z, tangent.z, radial.z, point.z),
                             (0, 0, 0, 1)))
            block = primitives.create_box(f"{name}_Tread{index + 1}",
                                          (block_width, block_length, depth))
            block.matrix_world = matrix
            assign_material(block, material)
            blocks.append(block)
    bpy.context.view_layer.update()
    return Assembly(name, [body] + blocks, {"body": body, "treads": blocks},
                    {"center": tuple(center_v), "axis": tuple(axis_v)},
                    {"outer_radius_m": radius, "width_m": width, "tread": mode,
                     "tread_count": len(blocks), "visual_only": True})


def road_wheel(name: str, center=(0, 0, 0), axis=(0, 1, 0), radius: float = 0.38,
               width: float = 0.16, hub_radius: float = 0.10,
               rim_ratio: float = 0.78, material=None, tire_material=None) -> Assembly:
    """Create a solid road wheel with hub and optional smooth tire."""
    radius, width = positive(radius, "radius"), positive(width, "width")
    hub_radius = positive(hub_radius, "hub_radius")
    rim_ratio = float(rim_ratio)
    if not 0.45 <= rim_ratio <= 0.95 or hub_radius >= radius * rim_ratio:
        raise ValueError("rim_ratio or hub_radius does not fit the wheel")
    center_v, axis_v, _ = _wheel_frame(center, axis)
    start, end = center_v - axis_v * width / 2, center_v + axis_v * width / 2
    rim = cylinder_between(name + "_Rim", start, end, radius * rim_ratio, 32)
    hub = cylinder_between(name + "_Hub", center_v - axis_v * width * .58,
                           center_v + axis_v * width * .58, hub_radius, 24)
    assign_material(rim, material); assign_material(hub, material)
    objects = [rim, hub]; tire_assembly = None
    if tire_material is not None:
        tire_assembly = tire(name + "_Tire", center_v, axis_v, radius, width,
                             "SMOOTH", material=tire_material)
        objects.extend(tire_assembly.objects)
    return Assembly(name, objects, {"rim": rim, "hub": hub, "tire": tire_assembly},
                    {"center": tuple(center_v), "axis": tuple(axis_v)},
                    {"radius_m": radius, "width_m": width, "visual_only": True})


def idler_wheel(name: str, center=(0, 0, 0), axis=(0, 1, 0), radius: float = .42,
                 width: float = .14, flange_height: float = .035,
                 material=None) -> Assembly:
    """Create a guide idler with a central tread and two retaining flanges."""
    radius, width = positive(radius, "radius"), positive(width, "width")
    flange = positive(flange_height, "flange_height")
    if flange >= radius * .25:
        raise ValueError("flange_height is too large")
    center_v, axis_v, _ = _wheel_frame(center, axis)
    tread = cylinder_between(name + "_Tread", center_v-axis_v*width/2,
                             center_v+axis_v*width/2, radius-flange, 32)
    flanges = []
    fw = width * .12
    for index, sign in enumerate((-1, 1)):
        c = center_v + axis_v * sign * (width-fw)/2
        flanges.append(cylinder_between(f"{name}_Flange{index+1}", c-axis_v*fw/2,
                                        c+axis_v*fw/2, radius, 32))
    for obj in [tread] + flanges: assign_material(obj, material)
    return Assembly(name, [tread] + flanges, {"tread": tread, "flanges": flanges},
                    {"center": tuple(center_v), "axis": tuple(axis_v)},
                    {"radius_m": radius, "visual_only": True})


def track_roller(name: str, center=(0, 0, 0), axis=(0, 1, 0), radius: float = .16,
                 width: float = .12, material=None) -> Assembly:
    """Create a compact return roller with a raised hub."""
    return road_wheel(name, center, axis, radius, width, radius * .28, .88,
                      material, None)


def drive_sprocket(name: str, center=(0, 0, 0), axis=(0, 1, 0), teeth: int = 18,
                    pitch: float = .11, width: float = .12,
                    bore_radius: float = .055, material=None) -> Assembly:
    """Create paired visual sprocket plates separated across the axle width."""
    width = positive(width, "width")
    center_v, axis_v, _ = _wheel_frame(center, axis)
    plate_width = width * .24
    plates = []
    for index, sign in enumerate((-1, 1)):
        c = center_v + axis_v * sign * (width-plate_width)/2
        plates.append(mechanical.sprocket(f"{name}_Plate{index+1}", c, axis_v,
                                          teeth, pitch, plate_width, bore_radius, material))
    hub = cylinder_between(name + "_Hub", center_v-axis_v*width/2,
                           center_v+axis_v*width/2, bore_radius*1.45, 24)
    assign_material(hub, material)
    pitch_radius = pitch / (2 * math.sin(math.pi / integer(teeth, "teeth", 8)))
    return Assembly(name, plates + [hub], {"plates": plates, "hub": hub},
                    {"center": tuple(center_v), "axis": tuple(axis_v)},
                    {"teeth": teeth, "pitch_m": pitch, "pitch_radius_m": pitch_radius,
                     "visual_only": True})


def capsule_track_path(wheel_centers: Iterable[Sequence[float]], wheel_radius: float,
                       axis=(0, 1, 0), arc_segments: int = 24) -> list[tuple[float, float, float]]:
    """Return a closed capsule path around collinear equal-radius wheels.

    The first and last wheel centers define the long direction; intermediate
    centers must lie in that line and inside its extent.
    """
    centers = [finite_vector(point, "wheel_center") for point in wheel_centers]
    if len(centers) < 2:
        raise ValueError("wheel_centers must contain at least two points")
    radius = positive(wheel_radius, "wheel_radius")
    axle = _unit(axis, "axis")
    travel = centers[-1] - centers[0]
    if travel.length <= radius * .25:
        raise ValueError("end wheel centers are too close")
    if abs(travel.normalized().dot(axle)) > 1e-6:
        raise ValueError("wheel-center direction must be perpendicular to axis")
    travel.normalize(); up = axle.cross(travel).normalized()
    length = (centers[-1] - centers[0]).length
    for center in centers[1:-1]:
        offset = center-centers[0]
        along = offset.dot(travel)
        if (offset-travel*along).length > 1e-5 or not 0 < along < length:
            raise ValueError("intermediate wheels must be collinear and ordered")
    segments = integer(arc_segments, "arc_segments", 4)
    first, last = centers[0], centers[-1]
    points = [tuple(first + up*radius), tuple(last + up*radius)]
    for step in range(1, segments + 1):
        angle = math.pi/2 - math.pi*step/segments
        points.append(tuple(last + up*(radius*math.sin(angle)) + travel*(radius*math.cos(angle))))
    points.append(tuple(first-up*radius))
    for step in range(1, segments + 1):
        angle = -math.pi/2 - math.pi*step/segments
        points.append(tuple(first + up*(radius*math.sin(angle)) + travel*(radius*math.cos(angle))))
    # Remove an accidental duplicate closure; closure is implicit to consumers.
    if (Vector(points[-1])-Vector(points[0])).length <= 1e-8: points.pop()
    return points


def track_links(name: str, path: Iterable[Sequence[float]], pitch: float = .11,
                width: float = .18, thickness: float = .035, axis=(0, 1, 0),
                link_fill: float = .82, material=None) -> Assembly:
    """Pitch-sample a closed path and create tangent-aligned solid links.

    The actual pitch is adjusted uniformly to close the loop and is reported in
    metadata together with closure error and requested pitch.
    """
    points = [finite_vector(point, "path point") for point in path]
    if len(points) < 4:
        raise ValueError("path must contain at least four points")
    pitch, width, thickness = (positive(pitch, "pitch"), positive(width, "width"),
                               positive(thickness, "thickness"))
    fill = float(link_fill)
    if not .2 <= fill <= 1.0:
        raise ValueError("link_fill must be between 0.2 and 1.0")
    axle = _unit(axis, "axis")
    lengths=[]; total=0.0
    for index, point in enumerate(points):
        delta=points[(index+1)%len(points)]-point
        if delta.length <= 1e-8: raise ValueError("path contains coincident adjacent points")
        if abs(delta.normalized().dot(axle)) > 1e-5:
            raise ValueError("path segments must lie perpendicular to axis")
        lengths.append(delta.length); total += delta.length
    count=max(4, int(round(total/pitch))); actual=total/count
    links=[]; segment_index=0; segment_start=0.0
    for index in range(count):
        distance=index*actual
        while distance >= segment_start+lengths[segment_index] and segment_index < len(points)-1:
            segment_start += lengths[segment_index]; segment_index += 1
        fraction=(distance-segment_start)/lengths[segment_index]
        start=points[segment_index]; end=points[(segment_index+1)%len(points)]
        point=start+(end-start)*fraction; tangent=(end-start).normalized()
        radial=tangent.cross(axle).normalized()
        matrix=Matrix(((axle.x, radial.x, tangent.x, point.x),
                       (axle.y, radial.y, tangent.y, point.y),
                       (axle.z, radial.z, tangent.z, point.z),
                       (0,0,0,1)))
        link=primitives.create_box(f"{name}_Link{index+1}",(width,thickness,actual*fill))
        link.matrix_world=matrix; assign_material(link,material); links.append(link)
    bpy.context.view_layer.update()
    return Assembly(name,links,{"links":links},{"path_start":tuple(points[0]),"axis":tuple(axle)},
                    {"link_count":count,"requested_pitch_m":pitch,"actual_pitch_m":actual,
                     "path_length_m":total,"closure_error_m":abs(total-count*actual),
                     "visual_only":True})


def continuous_track_loop(name: str, wheel_centers, wheel_radius: float,
                          axis=(0, 1, 0), pitch: float = .11, width: float = .18,
                          thickness: float = .035, arc_segments: int = 24,
                          material=None) -> Assembly:
    """Create a closed repeated-link loop around collinear equal-radius wheels."""
    path=capsule_track_path(wheel_centers,wheel_radius,axis,arc_segments)
    result=track_links(name,path,pitch,width,thickness,axis,material=material)
    result.parts["path_points"]=path
    result.metadata["wheel_radius_m"]=float(wheel_radius)
    result.metadata["wheel_centers"]=[tuple(finite_vector(c,"wheel_center")) for c in wheel_centers]
    return result


def suspension_mount(name: str, chassis_pivot, axle_center, wheel_axis=(0, 1, 0),
                     arm_width: float = .10, arm_depth: float = .07,
                     pivot_radius: float = .055, material=None) -> Assembly:
    """Create a trailing-arm visual suspension mount between pivot and axle."""
    pivot=finite_vector(chassis_pivot,"chassis_pivot"); axle=finite_vector(axle_center,"axle_center")
    axis=_unit(wheel_axis,"wheel_axis")
    if (axle-pivot).length <= pivot_radius*2: raise ValueError("suspension arm is too short")
    arm=box_between(name+"_Arm",pivot,axle,positive(arm_width,"arm_width"),positive(arm_depth,"arm_depth"),axis)
    piv=cylinder_between(name+"_Pivot",pivot-axis*arm_width*.65,pivot+axis*arm_width*.65,pivot_radius,24)
    axle_pin=cylinder_between(name+"_Axle",axle-axis*arm_width,axle+axis*arm_width,pivot_radius*.72,24)
    for obj in (arm,piv,axle_pin):assign_material(obj,material)
    return Assembly(name,[arm,piv,axle_pin],{"arm":arm,"pivot":piv,"axle":axle_pin},
                    {"chassis_pivot":tuple(pivot),"axle_center":tuple(axle),"wheel_axis":tuple(axis)},
                    {"visual_only":True})


__all__=["tire","road_wheel","idler_wheel","track_roller","drive_sprocket",
         "capsule_track_path","track_links","continuous_track_loop","suspension_mount"]
