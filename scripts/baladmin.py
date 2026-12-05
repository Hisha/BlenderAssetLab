#!/usr/bin/env python3
"""Reviewable release installer, activator, verifier and rollback tool.

Installing, activating and rolling back in the production layout requires root.
The ``--allow-unprivileged-fixture`` flag exists only for disposable test
prefixes and is rejected for the production prefix.
"""

import argparse
import json
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab.deployment import (  # noqa: E402
    DEFAULT_PREFIX,
    activate_release,
    current_version,
    install_release,
    list_installed,
    resolve_version,
    rollback_release,
    verify_prefix,
    verify_release,
)
from assetlab.release import ReleaseError  # noqa: E402


def _print(document, as_json=True):
    if as_json:
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        for key, value in document.items():
            print("{}: {}".format(key, value))


def _fixture_mode(args):
    prefix = Path(args.prefix).expanduser().absolute()
    if args.allow_unprivileged_fixture:
        if str(prefix) == str(DEFAULT_PREFIX):
            raise ReleaseError("the production prefix cannot be used as an unprivileged fixture")
        return True
    return False


def _root_owned(args):
    return not _fixture_mode(args)


def command_install(args):
    result = install_release(
        args.archive,
        args.manifest,
        prefix=args.prefix,
        trusted_manifest_sha256=args.trusted_manifest_sha256,
        require_root=not _fixture_mode(args),
    )
    _print(result, args.json)
    return 0


def command_list(args):
    result = list_installed(
        args.prefix,
        verify=not args.no_verify,
        require_root_owner=_root_owned(args),
    )
    _print(result, args.json)
    return 0


def command_verify_release(args):
    report = verify_release(
        args.prefix,
        args.version,
        require_root_owner=_root_owned(args),
    )
    _print(report, args.json)
    return 0 if report["ok"] else 1


def command_verify_prefix(args):
    report = verify_prefix(
        args.prefix,
        version=args.version,
        require_root_owner=_root_owned(args),
    )
    _print(report, args.json)
    return 0 if report["ok"] else 1


def command_activate(args):
    result = activate_release(
        args.prefix,
        args.version,
        require_root=not _fixture_mode(args),
    )
    _print(result, args.json)
    return 0


def command_rollback(args):
    result = rollback_release(
        args.prefix,
        to=args.to,
        require_root=not _fixture_mode(args),
    )
    _print(result, args.json)
    return 0


def command_current(args):
    version = current_version(args.prefix)
    document = {"prefix": str(Path(args.prefix).expanduser().absolute()), "current": version}
    _print(document, args.json)
    return 0 if version is not None else 1


def command_path(args):
    path = resolve_version(
        args.prefix,
        args.version,
        require_root_owner=_root_owned(args),
    )
    document = {"version": args.version, "path": str(path)}
    _print(document, args.json)
    return 0


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--prefix", default=str(DEFAULT_PREFIX))
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument(
        "--allow-unprivileged-fixture",
        action="store_true",
        help="allow a disposable non-production prefix for fixture tests",
    )

    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    install = subparsers.add_parser("install", parents=[common])
    install.add_argument("--archive", required=True)
    install.add_argument("--manifest", required=True)
    install.add_argument("--trusted-manifest-sha256")
    install.set_defaults(function=command_install)

    listing = subparsers.add_parser("list", parents=[common])
    listing.add_argument("--no-verify", action="store_true")
    listing.set_defaults(function=command_list)

    verify_release_parser = subparsers.add_parser("verify-release", parents=[common])
    verify_release_parser.add_argument("--version", required=True)
    verify_release_parser.set_defaults(function=command_verify_release)

    verify_prefix_parser = subparsers.add_parser("verify-prefix", parents=[common])
    verify_prefix_parser.add_argument("--version")
    verify_prefix_parser.set_defaults(function=command_verify_prefix)

    activate = subparsers.add_parser("activate", parents=[common])
    activate.add_argument("--version", required=True)
    activate.set_defaults(function=command_activate)

    rollback = subparsers.add_parser("rollback", parents=[common])
    rollback.add_argument("--to")
    rollback.set_defaults(function=command_rollback)

    current = subparsers.add_parser("current", parents=[common])
    current.set_defaults(function=command_current)

    path = subparsers.add_parser("path", parents=[common])
    path.add_argument("--version", required=True)
    path.set_defaults(function=command_path)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.function(args)
    except PermissionError as error:
        print("PERMISSION ERROR: {}".format(error), file=sys.stderr)
        return 3
    except ReleaseError as error:
        print("DEPLOYMENT ERROR: {}".format(error), file=sys.stderr)
        return 1
    except OSError as error:
        print("DEPLOYMENT ERROR: {}".format(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
