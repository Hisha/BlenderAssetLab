"""Reusable structural members and assemblies.

Every member is a closed solid aligned from ``start`` to ``end`` in world
space.  Cross-section X/Y roll is selected by ``up_hint``.  Assemblies retain
separate editable parts and expose named world-space attachment points.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

import bpy
from mathutils import Vector

from ._core import (Assembly, assign_material, box_between, cylinder_between,
                    finite_vector, hollow_between, integer, positive,
                    profile_between, segment)


def rectangular_beam(name: str, start: Sequence[float], end: Sequence[float],
                     width: float = 0.1, depth: float = 0.1,
                     up_hint: Sequence[float] = (0, 0, 1), material=None):
    """Create a rectangular solid beam spanning two world points."""
    return assign_material(box_between(name, start, end, width, depth, up_hint), material)


def round_beam(name: str, start: Sequence[float], end: Sequence[float],
               radius: float = 0.05, vertices: int = 24,
               up_hint: Sequence[float] = (0, 0, 1), material=None):
    """Create a round solid beam spanning two world points."""
    return assign_material(cylinder_between(name, start, end, radius, vertices, up_hint), material)


def rectangular_hollow_section(name: str, start: Sequence[float], end: Sequence[float],
                               width: float, height: float, wall: float,
                               up_hint: Sequence[float] = (0, 0, 1), material=None):
    """Create a closed rectangular tube with uniform wall thickness."""
    width, height, wall = positive(width, "width"), positive(height, "height"), positive(wall, "wall")
    if wall * 2.0 >= min(width, height):
        raise ValueError("wall must leave a positive inner opening")
    outer = [(-width / 2, -height / 2), (width / 2, -height / 2),
             (width / 2, height / 2), (-width / 2, height / 2)]
    iw, ih = width / 2 - wall, height / 2 - wall
    inner = [(-iw, -ih), (iw, -ih), (iw, ih), (-iw, ih)]
    return assign_material(hollow_between(name, outer, inner, start, end, up_hint), material)


def round_hollow_section(name: str, start: Sequence[float], end: Sequence[float],
                         outer_radius: float, wall: float, vertices: int = 32,
                         up_hint: Sequence[float] = (0, 0, 1), material=None):
    """Create a closed polygonal round tube."""
    outer_radius, wall = positive(outer_radius, "outer_radius"), positive(wall, "wall")
    count = integer(vertices, "vertices", 8)
    if wall >= outer_radius:
        raise ValueError("wall must be smaller than outer_radius")
    outer = [(outer_radius * math.cos(math.tau * i / count), outer_radius * math.sin(math.tau * i / count))
             for i in range(count)]
    inner_radius = outer_radius - wall
    inner = [(inner_radius * math.cos(math.tau * i / count), inner_radius * math.sin(math.tau * i / count))
             for i in range(count)]
    return assign_material(hollow_between(name, outer, inner, start, end, up_hint), material)


def profile_beam(name: str, profile: str, start: Sequence[float], end: Sequence[float],
                 width: float, height: float, thickness: float,
                 up_hint: Sequence[float] = (0, 0, 1), material=None):
    """Create an ``I``, ``U`` or ``L`` profile beam.

    The profile occupies local X ``width`` and local Y ``height``. ``U`` opens
    toward local +Y; ``L`` occupies the local -X and -Y edges.
    """
    kind = str(profile).upper()
    width, height, thickness = positive(width, "width"), positive(height, "height"), positive(thickness, "thickness")
    if thickness * 2.0 >= min(width, height):
        raise ValueError("thickness must be less than half width and height")
    x, y, t = width / 2, height / 2, thickness
    if kind == "I":
        points = [(-x, -y), (x, -y), (x, -y+t), (t/2, -y+t),
                  (t/2, y-t), (x, y-t), (x, y), (-x, y),
                  (-x, y-t), (-t/2, y-t), (-t/2, -y+t), (-x, -y+t)]
    elif kind == "U":
        points = [(-x, -y), (x, -y), (x, y), (x-t, y),
                  (x-t, -y+t), (-x+t, -y+t), (-x+t, y), (-x, y)]
    elif kind == "L":
        points = [(-x, -y), (x, -y), (x, -y+t), (-x+t, -y+t),
                  (-x+t, y), (-x, y)]
    else:
        raise ValueError("profile must be 'I', 'U' or 'L'")
    return assign_material(profile_between(name, points, start, end, up_hint), material)


def gusset(name: str, origin: Sequence[float], x_axis: Sequence[float], y_axis: Sequence[float],
           width: float, height: float, thickness: float, material=None):
    """Create a right-triangular gusset in the plane defined by two axes.

    ``origin`` is the right-angle vertex; width follows ``x_axis``, height
    follows ``y_axis`` and thickness is centered on the plane normal.
    """
    origin_v = finite_vector(origin, "origin")
    x = finite_vector(x_axis, "x_axis")
    y = finite_vector(y_axis, "y_axis")
    if x.length <= 1e-9 or y.length <= 1e-9:
        raise ValueError("gusset axes must be non-zero")
    x.normalize(); y = y - x * y.dot(x)
    if y.length <= 1e-9:
        raise ValueError("gusset axes must not be parallel")
    y.normalize(); normal = x.cross(y).normalized()
    width, height, thickness = positive(width, "width"), positive(height, "height"), positive(thickness, "thickness")
    obj = profile_between(name, [(0, 0), (width, 0), (0, height)],
                          origin_v-normal*thickness/2, origin_v+normal*thickness/2, y)
    return assign_material(obj, material)


def mounting_bracket(name: str, origin=(0, 0, 0), width: float = 0.3, height: float = 0.25,
                     depth: float = 0.12, plate_thickness: float = 0.02, material=None) -> Assembly:
    """Create an editable right-angle mounting bracket with two side gussets."""
    o = finite_vector(origin, "origin")
    width, height, depth, t = map(float, (width, height, depth, plate_thickness))
    for label, value in (("width", width), ("height", height), ("depth", depth), ("plate_thickness", t)):
        positive(value, label)
    if t >= min(width, height, depth):
        raise ValueError("plate_thickness is too large for the bracket")
    from references import primitives
    base = primitives.create_box(name+"_Base", (width, depth, t), o+Vector((0, depth/2, t/2)))
    back = primitives.create_box(name+"_Back", (width, t, height), o+Vector((0, t/2, height/2)))
    g1 = gusset(name+"_GussetL", o+Vector((-width/2+t, 0, t/2)), (0, 1, 0), (0, 0, 1), depth-t, height-t, t)
    g2 = gusset(name+"_GussetR", o+Vector((width/2-t, 0, t/2)), (0, 1, 0), (0, 0, 1), depth-t, height-t, t)
    objects = [assign_material(part, material) for part in (base, back, g1, g2)]
    return Assembly(name, objects, {"base": base, "back": back, "gussets": [g1, g2]},
                    {"base_center": tuple(o), "mount_face": tuple(o+Vector((0, 0, height)))})


def rectangular_frame(name: str, origin=(0, 0, 0), width: float = 2.0, height: float = 1.0,
                      member_width: float = 0.08, member_depth: float = 0.08,
                      x_axis=(1, 0, 0), y_axis=(0, 0, 1), cross_bracing: bool = False,
                      material=None) -> Assembly:
    """Create a four-member frame in an explicitly defined world plane."""
    o = finite_vector(origin, "origin"); x = finite_vector(x_axis, "x_axis"); y = finite_vector(y_axis, "y_axis")
    if x.length <= 1e-9 or y.length <= 1e-9:
        raise ValueError("frame axes must be non-zero")
    x.normalize(); y = y - x * y.dot(x)
    if y.length <= 1e-9:
        raise ValueError("frame axes must not be parallel")
    y.normalize()
    width, height = positive(width, "width"), positive(height, "height")
    positive(member_width, "member_width"); positive(member_depth, "member_depth")
    corners = [o, o+x*width, o+x*width+y*height, o+y*height]
    objects = []
    for i, (a, b) in enumerate(((corners[0], corners[1]), (corners[1], corners[2]),
                                (corners[2], corners[3]), (corners[3], corners[0]))):
        objects.append(rectangular_beam(f"{name}_Member{i+1}", a, b, member_width, member_depth, y, material))
    braces = []
    if cross_bracing:
        brace_size = min(member_width, member_depth) * 0.6
        braces = [rectangular_beam(name+"_BraceA", corners[0], corners[2], brace_size, brace_size, y, material),
                  rectangular_beam(name+"_BraceB", corners[1], corners[3], brace_size, brace_size, y, material)]
        objects.extend(braces)
    return Assembly(name, objects, {"members": objects[:4], "braces": braces},
                    {f"corner_{i}": tuple(point) for i, point in enumerate(corners)},
                    {"width": width, "height": height})


def truss(name: str, start: Sequence[float], end: Sequence[float], height: float = 0.5,
          bays: int = 4, member_radius: float = 0.035, up_hint=(0, 0, 1), material=None) -> Assembly:
    """Create a planar Warren truss along arbitrary endpoints."""
    first, last, direction, length = segment(start, end)
    height = positive(height, "height"); bays = integer(bays, "bays", 2)
    up = finite_vector(up_hint, "up_hint"); up = up - direction * up.dot(direction)
    if up.length <= 1e-9:
        raise ValueError("up_hint must not be parallel to the truss")
    up.normalize()
    bottom = [first + direction * (length*i/bays) for i in range(bays+1)]
    top = [point + up*height for point in bottom]
    objects = [round_beam(name+"_Bottom", first, last, member_radius, material=material),
               round_beam(name+"_Top", top[0], top[-1], member_radius, material=material)]
    verticals = [round_beam(f"{name}_Vertical{i}", bottom[i], top[i], member_radius, material=material)
                 for i in range(bays+1)]
    diagonals = []
    for i in range(bays):
        a, b = (bottom[i], top[i+1]) if i % 2 == 0 else (top[i], bottom[i+1])
        diagonals.append(round_beam(f"{name}_Diagonal{i}", a, b, member_radius, material=material))
    objects.extend(verticals + diagonals)
    return Assembly(name, objects, {"chords": objects[:2], "verticals": verticals, "diagonals": diagonals},
                    {"start": tuple(first), "end": tuple(last), "top_start": tuple(top[0]), "top_end": tuple(top[-1])},
                    {"visual_structural_only": True, "bays": bays})


def platform(name: str, origin=(0, 0, 0), size=(2.0, 1.0), deck_thickness: float = 0.04,
             frame_depth: float = 0.12, material=None) -> Assembly:
    """Create a solid deck on a rectangular supporting frame."""
    o = finite_vector(origin, "origin")
    if len(size) != 2:
        raise ValueError("size must contain width and depth")
    width, depth = positive(size[0], "size[0]"), positive(size[1], "size[1]")
    deck_thickness, frame_depth = positive(deck_thickness, "deck_thickness"), positive(frame_depth, "frame_depth")
    deck_center = o + Vector((0, 0, deck_thickness/2))
    from references import primitives
    deck = assign_material(primitives.create_box(name+"_Deck", (width, depth, deck_thickness), deck_center), material)
    z = -frame_depth/2
    frame = rectangular_frame(name+"_Frame", o+Vector((-width/2, -depth/2, z)), width, depth,
                              min(0.08, depth/5), frame_depth, (1, 0, 0), (0, 1, 0), True, material)
    objects = [deck] + frame.objects
    return Assembly(name, objects, {"deck": deck, "frame": frame},
                    {"deck_center": tuple(deck_center), "corner": tuple(o+Vector((-width/2, -depth/2, 0)))},
                    {"size": (width, depth), "deck_thickness": deck_thickness})


__all__ = ["rectangular_beam", "round_beam", "rectangular_hollow_section",
           "round_hollow_section", "profile_beam", "gusset", "mounting_bracket",
           "rectangular_frame", "truss", "platform"]
