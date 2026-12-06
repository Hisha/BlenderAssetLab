"""Independently reimport BAL-008 demo FBX and GLB files and verify geometry.

Runs in a fresh Blender process with an empty scene.  The saved source snapshot
from the builder is compared against each reimported mesh set for object count,
world dimensions and bounds (orientation), triangle count, signed volume and
material presence/base colours.

Usage::

    blender --background --factory-startup --python-exit-code 1 \
        --python tests/modeling/reimport_bal008_demo.py -- <output_dir> <name>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "references"))
import bpy

from references import export


def main(argv):
    if len(argv) != 2:
        raise SystemExit("usage: reimport_bal008_demo.py -- <output_dir> <name>")
    output = Path(argv[0]).resolve()
    name = argv[1]
    source = json.loads((output / "source_snapshot.json").read_text())
    results = {}
    passed = True
    for file_format, suffix in (("fbx", ".fbx"), ("glb", ".glb")):
        path = output / f"{name}{suffix}"
        if not path.is_file():
            results[file_format] = {"status": "FAIL", "reason": f"missing export {path}"}
            passed = False
            continue
        imported = export.import_asset(path, file_format, clear_scene=True)
        verification = export.verify_reimport(source, imported["objects"], require_names=False)
        results[file_format] = {
            "export_path": str(path),
            "bytes": path.stat().st_size,
            "mesh_count": imported["mesh_count"],
            "verification": verification,
        }
        if verification["status"] != "PASS":
            passed = False
    report = {
        "schema": "blenderassetlab.bal008-reimport.v1",
        "status": "PASS" if passed else "FAIL",
        "demo": name,
        "source_snapshot": source,
        "formats": results,
    }
    report_path = output / f"{name}_reimport_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(
        "BAL008_REIMPORT "
        + json.dumps(
            {
                "demo": name,
                "status": report["status"],
                "fbx": results.get("fbx", {}).get("verification", {}).get("status"),
                "glb": results.get("glb", {}).get("verification", {}).get("status"),
                "report": str(report_path),
            }
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []))
