#!/usr/bin/env python3
"""List or explicitly delete terminal jobs older than the retention policy."""

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab.worker_config import load_worker_config
from assetlab.worker_jobs import FINAL_STATES, JobStore


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--older-than-days", type=int)
    parser.add_argument("--delete", action="store_true", help="perform deletion; default is a dry run")
    args = parser.parse_args(argv)
    config = load_worker_config(args.config)
    days = config.retention_days if args.older_than_days is None else args.older_than_days
    if days < 1:
        parser.error("--older-than-days must be positive")
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    store = JobStore(config.database_path)
    candidates = []
    for job in store.list(limit=1000):
        if job["state"] in FINAL_STATES and job["completed_at"] and parse_time(job["completed_at"]) < cutoff:
            candidates.append(job["id"])
    deleted = []
    if args.delete:
        jobs_root = config.jobs_dir.resolve()
        for job_id in candidates:
            if not re.fullmatch(r"job_[0-9a-f]{32}", job_id):
                raise RuntimeError("refusing unsafe job identifier: {}".format(job_id))
            target = config.jobs_dir / job_id
            if os.path.lexists(str(target)):
                if target.is_symlink() or target.resolve().parent != jobs_root:
                    raise RuntimeError("refusing unsafe job directory: {}".format(target))
                shutil.rmtree(str(target))
            store.delete_terminal(job_id)
            deleted.append(job_id)
    print(json.dumps({"status": "PASS", "dry_run": not args.delete, "retention_days": days,
                      "candidates": candidates, "deleted": deleted}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
