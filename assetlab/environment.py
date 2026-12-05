"""Blender runtime requirements shared by the toolkit and remote runner."""

import re

BLENDER_REQUIRED = "4.5.17"
_VERSION_LINE = re.compile(
    r"^Blender\s+(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"
    r"(?:\s+LTS)?\s*$"
)


class BlenderVersionError(RuntimeError):
    """The Blender executable does not satisfy the required version."""


def parse_blender_version(line):
    """Return ``(major, minor, patch)`` from a Blender version line.

    Only the first output line of ``blender --version`` is accepted. Raises
    :class:`BlenderVersionError` for missing, malformed or abbreviated values.
    """
    if not isinstance(line, str):
        raise BlenderVersionError("Blender version line must be text")
    match = _VERSION_LINE.match(line.strip())
    if not match:
        raise BlenderVersionError("unrecognised Blender version line: {!r}".format(line))
    return tuple(int(match.group(name)) for name in ("major", "minor", "patch"))


def require_blender_version(line, required=BLENDER_REQUIRED):
    """Return the parsed version and raise unless it equals ``required``.

    Equality, not a minimum, is intentional: the toolkit is verified only
    against the pinned Blender release.
    """
    actual = parse_blender_version(line)
    expected = parse_blender_version("Blender {}".format(required))
    if actual != expected:
        raise BlenderVersionError(
            "Blender {} is required, found {}".format(
                required, ".".join(str(part) for part in actual)
            )
        )
    return actual
