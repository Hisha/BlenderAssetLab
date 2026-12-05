#!/usr/bin/env python3
"""Run the BlenderAssetLab worker service."""

import argparse
import json
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab.worker_config import WorkerConfigError, load_token, load_worker_config
from assetlab.worker_service import serve


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="absolute or relative worker JSON configuration")
    parser.add_argument("--check-config", action="store_true", help="validate configuration and exit")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        config = load_worker_config(args.config)
        token = load_token(config.token_file)
        if args.check_config:
            print(json.dumps({"status": "PASS", "worker_id": config.worker_id, "bind": "{}:{}".format(config.bind_host, config.port)}, sort_keys=True))
            return 0
        serve(config, token)
        return 0
    except (WorkerConfigError, OSError, RuntimeError) as error:
        print("worker error: {}".format(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
