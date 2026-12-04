"""Controlled remote job fixture for runner failure-propagation tests.

Writes a small JSON marker into the run output directory, then exits with the
requested status. It is not a reference test and is never auto-discovered.
"""

import argparse
import json
import os
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exit-code", type=int, default=0)
    parser.add_argument("--label", default="probe")
    args = parser.parse_args()
    output_root = Path(os.environ.get("BAL_OUTPUT_DIR") or "output")
    output_dir = output_root / "command_probe"
    output_dir.mkdir(parents=True, exist_ok=True)
    document = {
        "label": args.label,
        "hostname": socket.gethostname(),
        "cwd": str(Path.cwd()),
        "output_root": str(output_root),
        "exit_code": args.exit_code,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    (output_dir / "{}.json".format(args.label)).write_text(
        json.dumps(document, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(document, sort_keys=True))
    return args.exit_code


if __name__ == "__main__":
    sys.exit(main())
