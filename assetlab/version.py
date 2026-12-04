"""Single authoritative toolkit version, loaded from the repository VERSION file."""

from pathlib import Path

VERSION_FILE = Path(__file__).resolve().parent.parent / "VERSION"


def read_version(version_file=None):
    """Return the stripped version string from ``VERSION``.

    The file is the only authoritative version source. Every Python consumer
    reads it through this function instead of duplicating a version literal.
    """
    path = Path(version_file) if version_file is not None else VERSION_FILE
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise RuntimeError("cannot read version file {}: {}".format(path, error))
    if not value or len(value.split()) != 1:
        raise RuntimeError("version file must contain one non-empty line: {}".format(path))
    return value


__version__ = read_version()
