"""Configurable industrial Principled BSDF material presets.

Procedural noise/bump nodes remain editable in Blender but are not preserved as
procedural shaders by FBX or GLB. Bake textures before export when the exact
procedural appearance must survive outside Blender.
"""

from __future__ import annotations
import math
import bpy
from references import materials

EXPORT_LIMITATION = "Procedural nodes require baking for faithful FBX/GLB export."


def _range(value,label,low=0.0,high=1.0):
    value=float(value)
    if not math.isfinite(value) or not low<=value<=high:raise ValueError(f"{label} must be between {low} and {high}")
    return value


def _tag(material,category,procedural=False):
    material["bal_material_category"]=category;material["bal_procedural"]=bool(procedural)
    material["bal_export_limitation"]=EXPORT_LIMITATION if procedural else "Principled scalar values generally export; verify target renderer."
    return material


def painted_steel(name="PaintedSteel",color=(.18,.28,.38,1),roughness=.34,
                  metallic=.05,variation: float=0.0):
    """Create coated steel; surface is mostly dielectric paint."""
    roughness=_range(roughness,"roughness");metallic=_range(metallic,"metallic");variation=_range(variation,"variation")
    mat=materials.create_principled_material(name,color,metallic,roughness)
    if variation>0:
        materials.add_noise_texture(mat,scale=7+variation*18,detail=2.5,roughness=.55,
                                    color_a=tuple(max(0,float(c)*(1-variation*.22)) for c in color[:3])+(1,),
                                    color_b=tuple(min(1,float(c)*(1+variation*.12)) for c in color[:3])+(1,),
                                    bump_strength=variation*.18,bump_distance=.002)
    return _tag(mat,"painted_steel",variation>0)


def bare_metal(name="BareMetal",color=(.48,.5,.53,1),roughness=.24,variation: float=0.0):
    """Create fully metallic unfinished steel/aluminum-like material."""
    roughness=_range(roughness,"roughness");variation=_range(variation,"variation")
    mat=materials.create_metal_material(name,color,roughness)
    if variation>0:materials.add_noise_texture(mat,scale=18,detail=3,roughness=.6,color_a=(.22,.23,.24,1),color_b=color,bump_strength=.12*variation,bump_distance=.001)
    return _tag(mat,"bare_metal",variation>0)


def worn_metal(name="WornMetal",base_color=(.16,.2,.24,1),wear_color=(.52,.5,.46,1),
               roughness=.48,wear_scale=5.0,bump_strength=.22):
    """Create procedural worn metal variation (visual, not physically layered paint)."""
    roughness=_range(roughness,"roughness");wear_scale=float(wear_scale);bump_strength=float(bump_strength)
    if not math.isfinite(wear_scale) or wear_scale<=0:raise ValueError("wear_scale must be positive")
    if not math.isfinite(bump_strength) or bump_strength<0:raise ValueError("bump_strength must be non-negative")
    mat=materials.create_principled_material(name,base_color,.72,roughness)
    materials.add_noise_texture(mat,scale=wear_scale,detail=4,roughness=.7,color_a=base_color,color_b=wear_color,bump_strength=bump_strength,bump_distance=.003)
    return _tag(mat,"worn_metal",True)


def rubber(name="IndustrialRubber",color=(.025,.03,.035,1),roughness=.72,variation=.0):
    """Create a nonmetallic rubber preset with optional fine procedural grain."""
    roughness=_range(roughness,"roughness");variation=_range(variation,"variation")
    mat=materials.create_dielectric_material(name,color,roughness,ior=1.52)
    if variation>0:materials.add_noise_texture(mat,scale=45,detail=2,roughness=.65,color_a=color,color_b=tuple(min(1,c*1.8) for c in color[:3])+(1,),bump_strength=.16*variation,bump_distance=.0008)
    return _tag(mat,"rubber",variation>0)


def industrial_glass(name="IndustrialGlass",color=(.72,.88,.92,1),roughness=.06,ior=1.46):
    """Create transmissive glass suitable for guards and indicator lenses."""
    roughness=_range(roughness,"roughness");ior=float(ior)
    if not math.isfinite(ior) or not 1<=ior<=2.5:raise ValueError("ior must be between 1 and 2.5")
    return _tag(materials.create_glass_material(name,color,roughness,ior),"glass",False)


def emissive_indicator(name="Indicator",color=(.1,1,.16,1),strength=4.0,off_color=None):
    """Create an emissive indicator; ``off_color`` sets its non-emissive base."""
    strength=float(strength)
    if not math.isfinite(strength) or strength<0:raise ValueError("strength must be non-negative")
    values=None
    if off_color is not None:
        values=tuple(float(v) for v in off_color)
        if len(values) not in {3,4} or any(not 0<=v<=1 for v in values):raise ValueError("off_color must contain 3 or 4 values in 0..1")
        if len(values)==3:values=values+(1,)
    mat=materials.create_emissive_material(name,color,strength)
    if values is not None:
        materials.principled_node(mat).inputs["Base Color"].default_value=values
    return _tag(mat,"emissive_indicator",False)


def assign(obj,material):
    """Assign an industrial material, reusing an existing matching slot."""
    return materials.assign_material(obj,material)


def standard_palette(prefix="Industrial"):
    """Return a practical named palette of seven reusable materials."""
    return {"paint":painted_steel(prefix+"Paint"),"paint_worn":painted_steel(prefix+"PaintWorn",variation=.35),
            "metal":bare_metal(prefix+"Metal"),"worn":worn_metal(prefix+"Worn"),
            "rubber":rubber(prefix+"Rubber",variation=.2),"glass":industrial_glass(prefix+"Glass"),
            "indicator":emissive_indicator(prefix+"Indicator")}


__all__=["EXPORT_LIMITATION","painted_steel","bare_metal","worn_metal","rubber","industrial_glass","emissive_indicator","assign","standard_palette"]
