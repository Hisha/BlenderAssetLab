"""Independently validate retrieved worker-demo artifacts inside Blender."""

import argparse
import json
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-dir", required=True)
    parser.add_argument("--toolkit-root", required=True)
    args, _ = parser.parse_known_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    root = Path(args.artifact_dir)
    toolkit = Path(args.toolkit_root)
    sys.path.insert(0, str(toolkit / "references"))
    import export
    import rendering

    expected = {"demo.blend", "demo.fbx", "demo.glb", "preview.png", "validation_report.json"}
    missing = sorted(name for name in expected if not (root / name).is_file())
    if missing:
        raise RuntimeError("missing demo artifacts: {}".format(missing))
    report = json.loads((root / "validation_report.json").read_text(encoding="utf-8"))
    blend = export.blend_report(root / "demo.blend")
    pixels = rendering.validate_render(root / "preview.png", expected_size=(320, 240))
    imported = export.import_asset(root / "demo.glb", file_format="GLB", clear_scene=True)
    mesh_objects = [obj for obj in imported["objects"] if obj.type == "MESH"]
    glb_mesh_names = [obj.name for obj in mesh_objects]
    glb_snapshot = imported["snapshot"]
    imported_fbx = export.import_asset(root / "demo.fbx", file_format="FBX", clear_scene=True)
    fbx_mesh_objects = [obj for obj in imported_fbx["objects"] if obj.type == "MESH"]
    result = {
        "status": "PASS" if report.get("status") == "PASS" and blend["status"] == "PASS" and mesh_objects and fbx_mesh_objects else "FAIL",
        "report_status": report.get("status"), "blend": blend,
        "render_statistics": pixels, "glb_mesh_objects": glb_mesh_names,
        "glb_snapshot": glb_snapshot,
        "fbx_mesh_objects": [obj.name for obj in fbx_mesh_objects],
        "fbx_snapshot": imported_fbx["snapshot"],
    }
    destination = root / "independent_validation.json"
    destination.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    if result["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
