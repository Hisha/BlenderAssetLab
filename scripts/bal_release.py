#!/usr/bin/env python3
"""Build, inspect and verify deterministic BlenderAssetLab release packages."""

import argparse
import json
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab.release import (  # noqa: E402
    DEFAULT_ALLOWLIST,
    DEFAULT_OUTPUT_DIR,
    ReleaseError,
    build_release,
    load_manifest,
    sha256_file,
    verify_archive,
)


def _print(document):
    print(json.dumps(document, indent=2, sort_keys=True))


def command_build(args):
    reference = args.commit or args.tag
    if not reference:
        raise ReleaseError("--tag or --commit is required")
    result = build_release(
        args.repo,
        reference,
        output_dir=args.output_dir,
        tag=args.tag,
        expected_version=args.version,
    )
    _print(result)
    return 0


def command_verify(args):
    manifest = load_manifest(args.manifest)
    report = verify_archive(
        args.archive,
        manifest,
        expected_manifest_sha256=args.expected_manifest_sha256,
        expected_archive_sha256=args.expected_archive_sha256,
        manifest_path=args.manifest,
    )
    report["manifest_sha256"] = sha256_file(args.manifest)
    report["version"] = manifest["toolkit_version"]
    report["commit"] = manifest["commit"]
    report["status"] = "PASS"
    _print(report)
    return 0


def command_inspect(args):
    manifest = load_manifest(args.manifest)
    _print(
        {
            "version": manifest["toolkit_version"],
            "commit": manifest["commit"],
            "tag": manifest["tag"],
            "blender_required": manifest["blender_required"],
            "file_count": manifest["file_count"],
            "total_bytes": manifest["total_bytes"],
            "content_digest_sha256": manifest["content_digest_sha256"],
            "archive": manifest["archive"],
            "manifest_sha256": sha256_file(args.manifest),
        }
    )
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="build a release from committed Git objects")
    build.add_argument("--repo", default=str(REPOSITORY_ROOT))
    build.add_argument("--tag", help="existing Git tag (for example v1.0.0)")
    build.add_argument("--commit", help="explicit commit or revision")
    build.add_argument("--version", help="expected VERSION value")
    build.add_argument(
        "--output-dir",
        default=str(REPOSITORY_ROOT / DEFAULT_OUTPUT_DIR),
        help="artifact directory (default: output/releases)",
    )
    build.set_defaults(function=command_build)

    verify = subparsers.add_parser("verify", help="verify an archive against a manifest")
    verify.add_argument("--archive", required=True)
    verify.add_argument("--manifest", required=True)
    verify.add_argument("--expected-manifest-sha256")
    verify.add_argument("--expected-archive-sha256")
    verify.set_defaults(function=command_verify)

    inspect = subparsers.add_parser("inspect", help="summarise a manifest")
    inspect.add_argument("--manifest", required=True)
    inspect.set_defaults(function=command_inspect)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.function(args)
    except ReleaseError as error:
        print("RELEASE ERROR: {}".format(error), file=sys.stderr)
        return 1
    except OSError as error:
        print("RELEASE ERROR: {}".format(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
