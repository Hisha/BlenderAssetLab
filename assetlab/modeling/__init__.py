"""High-level, headless-safe procedural modeling tools.

All dimensions are meters.  Blender's right-handed Z-up coordinates are used
unless a function explicitly describes a local attachment frame.
"""

from . import (armor_panels, mechanical_components, structural_components,
               surface_detailing, surface_placement, hydraulic_systems)
from . import industrial_materials
from . import cooling_systems
from . import power_systems
from . import access_systems
from . import asset_finishing
from . import asset_pipeline
from . import tracks_and_wheels
from . import articulated_assemblies
from . import hull_geometry
from . import cabling_systems
from . import modular_connections
from . import architectural_components
from . import containers_and_tanks
from . import tooling_components
from . import mechanical_assembly
from . import assembly_validation

__all__ = ["armor_panels", "mechanical_components", "structural_components",
           "surface_detailing", "surface_placement", "hydraulic_systems",
           "industrial_materials", "cooling_systems", "power_systems",
           "access_systems", "asset_finishing", "asset_pipeline", "tracks_and_wheels",
           "articulated_assemblies", "hull_geometry", "cabling_systems",
           "modular_connections", "architectural_components", "containers_and_tanks",
           "tooling_components", "mechanical_assembly", "assembly_validation"]
