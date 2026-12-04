"""Independent Blender tests for references/rendering.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import REPORT_DIR, run, reset_scene

import bpy

import rendering

RENDER_DIR = REPORT_DIR / "renders"


def test(checker):
    # Render configuration -------------------------------------------------
    scene = bpy.context.scene
    rendering.configure_cycles(scene, samples=12, resolution=(80, 60), threads=3, transparent=False)
    checker.equal("engine", scene.render.engine, "CYCLES")
    checker.equal("device", scene.cycles.device, "CPU")
    checker.equal("samples", scene.cycles.samples, 12)
    checker.check("adaptive_disabled", not scene.cycles.use_adaptive_sampling, measured=scene.cycles.use_adaptive_sampling, expected=False)
    checker.equal("threads_mode", scene.render.threads_mode, "FIXED")
    checker.equal("threads", scene.render.threads, 3)
    checker.equal("resolution_x", scene.render.resolution_x, 80)
    checker.equal("resolution_y", scene.render.resolution_y, 60)
    checker.equal("resolution_percentage", scene.render.resolution_percentage, 100)
    checker.check("film_transparent", not scene.render.film_transparent, measured=scene.render.film_transparent, expected=False)
    checker.equal("file_format", scene.render.image_settings.file_format, "PNG")
    checker.equal("color_mode", scene.render.image_settings.color_mode, "RGBA")
    checker.equal("color_depth", scene.render.image_settings.color_depth, "8")
    checker.equal("view_transform", scene.view_settings.view_transform, "Standard")

    path = rendering.configure_png_output(scene, RENDER_DIR / "test_config.png", transparent=True)
    checker.check("output_suffix", path.suffix == ".png", measured=path.suffix, expected=".png")
    checker.check("output_parent_exists", path.parent.is_dir(), measured=path.parent.is_dir(), expected=True)
    checker.check("output_transparent", scene.render.film_transparent, measured=scene.render.film_transparent, expected=True)
    checker.equal("output_filepath", Path(scene.render.filepath), path)

    # Actual opaque render -------------------------------------------------
    reset_scene()
    demo_scene = rendering.create_render_demo_scene()
    opaque_path = RENDER_DIR / "test_render_opaque.png"
    opaque = rendering.render_scene(
        bpy.context.scene,
        opaque_path,
        samples=8,
        resolution=(64, 48),
        threads=2,
        transparent=False,
        validate=True,
    )
    checker.check("opaque_file_exists", Path(opaque["path"]).is_file(), measured=Path(opaque["path"]).is_file(), expected=True)
    checker.check("opaque_file_nonempty", opaque["statistics"]["bytes"] > 0, measured=opaque["statistics"]["bytes"], expected="> 0")
    checker.equal("opaque_width", opaque["statistics"]["width"], 64)
    checker.equal("opaque_height", opaque["statistics"]["height"], 48)
    checker.equal("opaque_channels", opaque["statistics"]["channels"], 4)
    checker.close("opaque_alpha_min", opaque["statistics"]["alpha_min"], 1.0, abs_tol=0.01)
    checker.close("opaque_alpha_max", opaque["statistics"]["alpha_max"], 1.0, abs_tol=0.01)
    checker.check("opaque_fraction_full", opaque["statistics"]["opaque_fraction"] > 0.99, measured=opaque["statistics"]["opaque_fraction"], expected="> 0.99")
    checker.check("opaque_color_range", opaque["statistics"]["rgb_range"] > 0.02, measured=opaque["statistics"]["rgb_range"], expected="> 0.02")
    checker.check("opaque_color_std", opaque["statistics"]["rgb_std"] > 0.002, measured=opaque["statistics"]["rgb_std"], expected="> 0.002")
    checker.check("opaque_render_duration", opaque["seconds"] > 0.0, measured=opaque["seconds"], expected="> 0")
    checker.equal("opaque_demo_objects", len(demo_scene["objects"]), 3)
    checker.equal("opaque_scene_camera", bpy.context.scene.camera, demo_scene["camera"])

    # Actual transparent render --------------------------------------------
    transparent_path = RENDER_DIR / "test_render_transparent.png"
    transparent = rendering.render_scene(
        bpy.context.scene,
        transparent_path,
        samples=4,
        resolution=(64, 48),
        threads=2,
        transparent=True,
        validate=True,
    )
    stats = transparent["statistics"]
    checker.equal("transparent_width", stats["width"], 64)
    checker.equal("transparent_height", stats["height"], 48)
    checker.check("transparent_alpha_min", stats["alpha_min"] <= 0.01, measured=stats["alpha_min"], expected="<= 0.01")
    checker.check("transparent_alpha_max", stats["alpha_max"] >= 0.99, measured=stats["alpha_max"], expected=">= 0.99")
    checker.check("transparent_fraction", stats["transparent_fraction"] > 0.05, measured=stats["transparent_fraction"], expected="> 0.05")
    checker.check("transparent_has_opaque_pixels", stats["opaque_fraction"] > 0.01 and stats["opaque_fraction"] < 0.99, measured=stats["opaque_fraction"], expected="0.01 < f < 0.99")
    checker.check("transparent_color_range", stats["rgb_range"] > 0.02, measured=stats["rgb_range"], expected="> 0.02")
    checker.check("transparent_scene_flag", bpy.context.scene.render.film_transparent, measured=bpy.context.scene.render.film_transparent, expected=True)

    # Negative validation: uniform and transparent images ------------------
    uniform_path = RENDER_DIR / "test_uniform.png"
    rendering.save_uniform_test_image(uniform_path, color=(0.5, 0.5, 0.5, 1.0), size=(8, 8))
    checker.check("uniform_file_exists", uniform_path.is_file(), measured=uniform_path.is_file(), expected=True)
    checker.raises("reject_uniform_image", rendering.RenderValidationError, lambda: rendering.validate_render(uniform_path))
    checker.raises("reject_uniform_wrong_size", rendering.RenderValidationError, lambda: rendering.validate_render(uniform_path, expected_size=(16, 16)))

    blank_path = RENDER_DIR / "test_blank_transparent.png"
    rendering.save_uniform_test_image(blank_path, color=(0.0, 0.0, 0.0, 0.0), size=(8, 8))
    checker.raises("reject_fully_transparent_image", rendering.RenderValidationError, lambda: rendering.validate_render(blank_path))

    missing_path = RENDER_DIR / "test_missing_render.png"
    if missing_path.exists():
        missing_path.unlink()
    checker.raises("reject_missing_image", rendering.RenderValidationError, lambda: rendering.image_statistics(missing_path))
    checker.raises("reject_missing_validation", rendering.RenderValidationError, lambda: rendering.validate_render(missing_path))

    corrupt_path = RENDER_DIR / "test_corrupt.png"
    corrupt_path.write_bytes(b"this is not a png")
    checker.raises("reject_corrupt_image", rendering.RenderValidationError, lambda: rendering.image_statistics(corrupt_path))
    checker.raises("reject_corrupt_validation", rendering.RenderValidationError, lambda: rendering.validate_render(corrupt_path))

    empty_path = RENDER_DIR / "test_empty.png"
    empty_path.write_bytes(b"")
    checker.raises("reject_empty_image", rendering.RenderValidationError, lambda: rendering.image_statistics(empty_path))

    # Invalid input --------------------------------------------------------
    checker.raises("reject_zero_samples", ValueError, lambda: rendering.configure_cycles(scene, samples=0))
    checker.raises("reject_high_samples", ValueError, lambda: rendering.configure_cycles(scene, samples=99999))
    checker.raises("reject_zero_threads", ValueError, lambda: rendering.configure_cycles(scene, threads=0))
    checker.raises("reject_zero_width", ValueError, lambda: rendering.configure_cycles(scene, resolution=(0, 100)))
    checker.raises("reject_negative_height", ValueError, lambda: rendering.configure_cycles(scene, resolution=(100, -1)))
    checker.raises("reject_short_resolution", ValueError, lambda: rendering.configure_cycles(scene, resolution=(100,)))
    checker.raises("reject_bad_bounces", ValueError, lambda: rendering.configure_cycles(scene, max_bounces=-1))
    checker.raises("reject_non_bool_transparent", TypeError, lambda: rendering.configure_cycles(scene, transparent="yes"))
    checker.raises("reject_non_png_output", ValueError, lambda: rendering.configure_png_output(scene, RENDER_DIR / "bad.jpg"))
    checker.raises("reject_null_scene", ValueError, lambda: rendering.render_scene(None, RENDER_DIR / "none.png"))
    checker.raises("reject_non_scene", TypeError, lambda: rendering.render_scene(object(), RENDER_DIR / "none.png"))
    checker.raises("reject_uniform_color_length", ValueError, lambda: rendering.save_uniform_test_image(RENDER_DIR / "bad.png", color=(1.0, 1.0, 1.0)))
    checker.raises("reject_uniform_color_range", ValueError, lambda: rendering.save_uniform_test_image(RENDER_DIR / "bad.png", color=(2.0, 0.0, 0.0, 1.0)))
    checker.raises("reject_uniform_zero_size", ValueError, lambda: rendering.save_uniform_test_image(RENDER_DIR / "bad.png", size=(0, 8)))
    checker.raises("reject_uniform_non_png", ValueError, lambda: rendering.save_uniform_test_image(RENDER_DIR / "bad.bmp"))

    # Demo -----------------------------------------------------------------
    reset_scene()
    demo = rendering.render_demo(
        output_dir=RENDER_DIR / "test_demo",
        samples=4,
        resolution=(64, 48),
        threads=2,
    )
    checker.check("demo_opaque_file", Path(demo["opaque"]["path"]).is_file(), measured=demo["opaque"]["path"], expected="existing file")
    checker.check("demo_transparent_file", Path(demo["transparent"]["path"]).is_file(), measured=demo["transparent"]["path"], expected="existing file")
    checker.equal("demo_opaque_size", (demo["opaque"]["statistics"]["width"], demo["opaque"]["statistics"]["height"]), (64, 48))
    checker.equal("demo_transparent_size", (demo["transparent"]["statistics"]["width"], demo["transparent"]["statistics"]["height"]), (64, 48))
    checker.check("demo_opaque_color_range", demo["opaque"]["statistics"]["rgb_range"] > 0.02, measured=demo["opaque"]["statistics"]["rgb_range"], expected="> 0.02")
    checker.check("demo_transparent_alpha", demo["transparent"]["statistics"]["alpha_min"] <= 0.01, measured=demo["transparent"]["statistics"]["alpha_min"], expected="<= 0.01")
    checker.equal("demo_scene_object_count", len(demo["scene"]["objects"]), 3)
    checker.equal("demo_scene_camera", bpy.context.scene.camera, demo["scene"]["camera"])


run("rendering", test)
