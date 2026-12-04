"""Headless CPU Cycles rendering and programmatic render validation.

This module is deliberately CPU-only: the supported hardware has no usable GPU
render device. Rendering is blocking, so callers should run it from a headless
Blender process and impose their own external timeout.

Rendered PNGs are validated by reading their pixels through Blender's image API
and computing statistics with numpy. Image-reading tools are never used. A render
is rejected when it is missing, has the wrong size, is completely transparent,
or contains only a uniform color (blank).

Run the demonstration headlessly::

    blender --background --factory-startup --python references/rendering.py
"""

import math
import os
import sys
import time
from pathlib import Path

import bpy
import numpy as np

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class RenderValidationError(ValueError):
    """Raised when a rendered image is missing, corrupt, blank or transparent."""


def _validate_resolution(resolution):
    if len(resolution) != 2:
        raise ValueError("resolution must be (width, height)")
    width, height = (int(value) for value in resolution)
    if width <= 0 or height <= 0:
        raise ValueError("resolution dimensions must be positive")
    if width > 16384 or height > 16384:
        raise ValueError("resolution dimensions are unreasonably large")
    return width, height


def configure_cycles(
    scene=None,
    samples=64,
    resolution=(640, 480),
    threads=8,
    transparent=False,
    denoise=False,
    max_bounces=8,
    seed=0,
):
    """Configure a scene for CPU Cycles rendering with explicit threads.

    ``threads`` is the number of CPU render threads and is set with
    ``threads_mode='FIXED'`` so it is not silently replaced by the host default.
    ``transparent=True`` enables ``film_transparent`` for a transparent
    background. Cycles always uses the CPU device here; GPU rendering is not
    supported by the project hardware.
    """
    scene = scene or bpy.context.scene
    samples = int(samples)
    threads = int(threads)
    max_bounces = int(max_bounces)
    if samples < 1 or samples > 4096:
        raise ValueError("samples must be between 1 and 4096")
    if threads < 1 or threads > 128:
        raise ValueError("threads must be between 1 and 128")
    if max_bounces < 0 or max_bounces > 64:
        raise ValueError("max_bounces must be between 0 and 64")
    width, height = _validate_resolution(resolution)
    if not isinstance(transparent, bool):
        raise TypeError("transparent must be a bool")

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = bool(denoise)
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.max_bounces = max_bounces
    scene.cycles.seed = int(seed)
    scene.render.threads_mode = "FIXED"
    scene.render.threads = threads
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = transparent
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_file_extension = True
    scene.view_settings.view_transform = "Standard"
    return scene


def configure_png_output(scene, filepath, transparent=None):
    """Set PNG output and ensure the destination directory exists."""
    path = Path(filepath).expanduser()
    if path.suffix.lower() != ".png":
        raise ValueError("filepath must end with .png")
    path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = str(path)
    if transparent is not None:
        if not isinstance(transparent, bool):
            raise TypeError("transparent must be a bool")
        scene.render.film_transparent = transparent
    return path


def image_statistics(filepath):
    """Read a PNG and return measured pixel and file statistics.

    Raises ``RenderValidationError`` if the file is missing, is not a PNG, cannot
    be loaded, or has no pixel data. The returned dictionary contains dimensions,
    alpha coverage, RGB range/standard deviation, and the file size.
    """
    path = Path(filepath)
    if not path.is_file():
        raise RenderValidationError("render file does not exist: {}".format(path))
    size = path.stat().st_size
    if size <= 0:
        raise RenderValidationError("render file is empty: {}".format(path))
    with path.open("rb") as handle:
        signature = handle.read(8)
    if signature != PNG_SIGNATURE:
        raise RenderValidationError("file is not a valid PNG: {}".format(path))

    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        width, height = image.size
        channels = image.channels
        if width <= 0 or height <= 0:
            raise RenderValidationError("image has no dimensions: {}".format(path))
        pixels = np.asarray(image.pixels[:], dtype=np.float32)
        expected = width * height * channels
        if pixels.size != expected:
            raise RenderValidationError(
                "pixel buffer has {} values, expected {}".format(pixels.size, expected)
            )
        pixels = pixels.reshape((height, width, channels))
        if channels == 4:
            rgb = pixels[:, :, :3]
            alpha = pixels[:, :, 3]
        elif channels == 3:
            rgb = pixels
            alpha = np.ones((height, width), dtype=np.float32)
        else:
            raise RenderValidationError("unsupported image channel count: {}".format(channels))

        rgb_min = float(rgb.min())
        rgb_max = float(rgb.max())
        rgb_std = float(rgb.std())
        rgb_mean = float(rgb.mean())
        alpha_min = float(alpha.min())
        alpha_max = float(alpha.max())
        alpha_mean = float(alpha.mean())
        opaque_fraction = float(np.mean(alpha >= 0.99))
        transparent_fraction = float(np.mean(alpha <= 0.01))
        return {
            "path": str(path),
            "bytes": int(size),
            "width": int(width),
            "height": int(height),
            "channels": int(channels),
            "rgb_min": rgb_min,
            "rgb_max": rgb_max,
            "rgb_range": rgb_max - rgb_min,
            "rgb_std": rgb_std,
            "rgb_mean": rgb_mean,
            "alpha_min": alpha_min,
            "alpha_max": alpha_max,
            "alpha_mean": alpha_mean,
            "opaque_fraction": opaque_fraction,
            "transparent_fraction": transparent_fraction,
        }
    finally:
        bpy.data.images.remove(image)


def validate_render(
    filepath,
    expected_size=None,
    min_rgb_range=0.02,
    min_rgb_std=0.002,
    min_opaque_fraction=0.0001,
):
    """Validate that a render contains visible, non-uniform geometry.

    ``expected_size`` is ``(width, height)`` when the exact size is required.
    A completely transparent image, a blank uniform image, and an image with no
    visibly opaque pixels are all rejected. Returns the statistics dictionary.
    """
    stats = image_statistics(filepath)
    errors = []
    if expected_size is not None:
        width, height = _validate_resolution(expected_size)
        if (stats["width"], stats["height"]) != (width, height):
            errors.append(
                "dimensions {}x{} do not match expected {}x{}".format(
                    stats["width"], stats["height"], width, height
                )
            )
    if stats["alpha_max"] <= 0.01:
        errors.append("image is completely transparent (alpha max {:.4f})".format(stats["alpha_max"]))
    if stats["rgb_range"] < float(min_rgb_range):
        errors.append("image is uniform/blank (RGB range {:.6f})".format(stats["rgb_range"]))
    if stats["rgb_std"] < float(min_rgb_std):
        errors.append("image has no color variation (RGB std {:.6f})".format(stats["rgb_std"]))
    if stats["opaque_fraction"] < float(min_opaque_fraction):
        errors.append(
            "no opaque pixels (opaque fraction {:.6f})".format(stats["opaque_fraction"])
        )
    if errors:
        raise RenderValidationError("{}: {}".format(stats["path"], "; ".join(errors)))
    return stats


def render_scene(
    scene,
    filepath,
    samples=32,
    resolution=(320, 240),
    threads=4,
    transparent=False,
    denoise=False,
    max_bounces=8,
    validate=True,
):
    """Render ``scene`` to PNG and optionally validate the stored image.

    Returns ``{"path", "seconds", "samples", "resolution", "statistics"}``.
    The render call is synchronous; use an external timeout when running under
    automation.
    """
    if scene is None:
        raise ValueError("scene is required")
    if not hasattr(scene, "render"):
        raise TypeError("scene must be a Blender scene")
    configure_cycles(
        scene,
        samples=samples,
        resolution=resolution,
        threads=threads,
        transparent=transparent,
        denoise=denoise,
        max_bounces=max_bounces,
    )
    path = configure_png_output(scene, filepath, transparent=transparent)
    started = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    seconds = time.perf_counter() - started
    if not path.is_file() or path.stat().st_size <= 0:
        raise RenderValidationError("render did not produce a file: {}".format(path))
    stats = validate_render(path, expected_size=resolution) if validate else image_statistics(path)
    return {
        "path": str(path),
        "seconds": seconds,
        "samples": int(samples),
        "resolution": tuple(resolution),
        "transparent": bool(transparent),
        "statistics": stats,
    }


def save_uniform_test_image(filepath, color=(0.5, 0.5, 0.5, 1.0), size=(8, 8)):
    """Save a uniform test image; intended for validator negative tests.

    This is not a render. It exists so tests can prove that blank/uniform and
    transparent images are rejected by the same code path used for real renders.
    """
    width, height = _validate_resolution(size)
    values = [float(value) for value in color]
    if len(values) != 4 or not all(math.isfinite(value) for value in values):
        raise ValueError("color must contain four finite components")
    if not all(0.0 <= value <= 1.0 for value in values):
        raise ValueError("color components must be between 0 and 1")
    path = Path(filepath).expanduser()
    if path.suffix.lower() != ".png":
        raise ValueError("filepath must end with .png")
    path.parent.mkdir(parents=True, exist_ok=True)
    image = bpy.data.images.new("UniformTestImage", width=width, height=height, alpha=True)
    try:
        image.pixels = values * (width * height)
        image.filepath_raw = str(path)
        image.file_format = "PNG"
        image.save()
    finally:
        bpy.data.images.remove(image)
    if not path.is_file():
        raise RenderValidationError("test image was not written: {}".format(path))
    return path


def create_render_demo_scene():
    """Create a lit studio scene with a metal cube and an emissive sphere."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import camera_lighting
    import materials
    import primitives

    ground = primitives.create_plane("RenderGround", size=14.0, location=(0.0, 0.0, 0.0))
    cube = primitives.create_cube("RenderCube", size=2.2, location=(-1.8, 0.0, 1.1))
    sphere = primitives.create_uv_sphere(
        "RenderSphere", radius=1.25, segments=32, ring_count=16, location=(1.8, 0.7, 1.25)
    )
    ground_material = materials.create_principled_material(
        "RenderGroundMaterial", base_color=(0.12, 0.13, 0.16, 1.0), roughness=0.7
    )
    cube_material = materials.create_metal_material(
        "RenderCubeMaterial", base_color=(0.55, 0.65, 0.8, 1.0), roughness=0.22
    )
    sphere_material = materials.create_emissive_material(
        "RenderSphereMaterial", color=(1.0, 0.42, 0.12, 1.0), strength=3.0
    )
    materials.assign_material(ground, ground_material)
    materials.assign_material(cube, cube_material)
    materials.assign_material(sphere, sphere_material)

    bounds = camera_lighting.world_space_bounds([cube, sphere])
    camera = camera_lighting.create_camera("RenderCamera", lens=48.0)
    camera_lighting.frame_objects(
        camera, [ground, cube, sphere], margin=1.18, direction=(1.0, -1.25, 0.7)
    )
    camera_lighting.set_scene_camera(camera)
    lights = camera_lighting.create_studio_lighting(target=bounds["center"], radius=5.5)
    world = camera_lighting.configure_world(color=(0.025, 0.03, 0.04), strength=0.4)
    return {
        "objects": [ground, cube, sphere],
        "camera": camera,
        "lights": lights,
        "world": world,
    }


def render_demo(
    output_dir=None,
    samples=16,
    resolution=(320, 240),
    threads=4,
    transparent=False,
):
    """Render the demo scene and return opaque and transparent render reports."""
    output_dir = Path(
        output_dir
        or (
            Path(os.environ.get("BAL_OUTPUT_DIR") or (Path(__file__).resolve().parent.parent / "output"))
            / "demos"
            / "rendering"
        )
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    scene_data = create_render_demo_scene()
    opaque_path = output_dir / "rendering_demo.png"
    opaque = render_scene(
        bpy.context.scene,
        opaque_path,
        samples=samples,
        resolution=resolution,
        threads=threads,
        transparent=False,
        validate=True,
    )
    transparent_path = output_dir / "rendering_demo_transparent.png"
    transparent_report = render_scene(
        bpy.context.scene,
        transparent_path,
        samples=max(1, samples // 2),
        resolution=resolution,
        threads=threads,
        transparent=True,
        validate=True,
    )
    return {
        "scene": scene_data,
        "opaque": opaque,
        "transparent": transparent_report,
    }


if __name__ == "__main__":
    report = render_demo()
    print("Rendering demonstration (CPU Cycles):")
    for label in ("opaque", "transparent"):
        item = report[label]
        stats = item["statistics"]
        print(
            "  {:11s} file={} {}x{} seconds={:.2f} alpha=[{:.3f},{:.3f}] rgb_range={:.3f} bytes={}".format(
                label,
                Path(item["path"]).name,
                stats["width"],
                stats["height"],
                item["seconds"],
                stats["alpha_min"],
                stats["alpha_max"],
                stats["rgb_range"],
                stats["bytes"],
            )
        )
