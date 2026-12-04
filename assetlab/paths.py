"""Repository-relative path and Blender selection helpers."""

import os
import shutil
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ENV = "BAL_OUTPUT_DIR"
BLENDER_ENV = "BLENDER"


def output_root(explicit=None):
    """Return the generated-output root without requiring a home path.

    Precedence: explicit argument, ``BAL_OUTPUT_DIR``, then ``<repo>/output``.
    """
    candidate = explicit or os.environ.get(OUTPUT_ENV)
    path = Path(candidate).expanduser() if candidate else REPOSITORY_ROOT / "output"
    return path.resolve()


def output_dir(name, explicit=None):
    """Return and create ``<output root>/<name>``."""
    path = output_root(explicit) / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def blender_executable(explicit=None):
    """Resolve a Blender executable from an argument, environment or PATH."""
    candidate = explicit or os.environ.get(BLENDER_ENV)
    if candidate:
        path = Path(candidate).expanduser()
        if not path.is_file() or not os.access(str(path), os.X_OK):
            raise SystemExit(
                "Blender executable not found or not executable: {}".format(path)
            )
        return str(path)
    found = shutil.which("blender")
    if not found:
        raise SystemExit(
            "Blender executable not found. Use --blender, set {}, or add Blender "
            "to PATH.".format(BLENDER_ENV)
        )
    return found
