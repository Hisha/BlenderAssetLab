#!/usr/bin/env python3
"""Minimal BAL-003 verification client (not the BAL-004 client layer)."""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def request(base_url, token, method, path, document=None):
    data = None if document is None else json.dumps(document).encode("utf-8")
    headers = {"Authorization": "Bearer " + token}
    if data is not None:
        headers["Content-Type"] = "application/json"
    call = urllib.request.Request(base_url.rstrip("/") + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(call, timeout=30) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--token", required=True)
    parser.add_argument("--job-type", choices=("reference_suite", "hardware_acceptance"), required=True)
    parser.add_argument("--toolkit-version", default="1.0.0")
    parser.add_argument("--timeout", type=int, default=7200)
    parser.add_argument("--execution-timeout", type=int, help="server-side wall timeout (defaults to client timeout)")
    parser.add_argument("--cancel", action="store_true")
    parser.add_argument("--submit-only", action="store_true")
    args = parser.parse_args()
    _, job = request(args.url, args.token, "POST", "/api/v1/jobs", {
        "job_type": args.job_type, "toolkit_version": args.toolkit_version,
        "timeout_seconds": min(args.execution_timeout or args.timeout, 7200),
    })
    job_id = job["id"]
    if args.submit_only:
        print(json.dumps(job, sort_keys=True))
        return 0
    if args.cancel:
        _, result = request(args.url, args.token, "POST", "/api/v1/jobs/{}/cancel".format(job_id), {})
        print(json.dumps(result, sort_keys=True))
        return 0 if result["accepted"] else 1
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        _, job = request(args.url, args.token, "GET", "/api/v1/jobs/" + job_id)
        if job["state"] in ("succeeded", "failed", "cancelled", "timed_out", "interrupted"):
            print(json.dumps(job, sort_keys=True))
            return 0 if job["state"] == "succeeded" else 1
        time.sleep(0.25)
    raise SystemExit("client wait timed out for " + job_id)


if __name__ == "__main__":
    sys.exit(main())
