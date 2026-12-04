#!/usr/bin/env python3
"""Command-line entry point for the BlenderAssetLab remote test runner."""

import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab.remote import main

if __name__ == "__main__":
    sys.exit(main())
