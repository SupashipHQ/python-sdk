"""
Bump MAJOR.MINOR.PATCH in pyproject.toml and src/supaship/__init__.py.

Usage: python bump_version.py patch|minor|major

If GITHUB_ENV is set, appends NEW_VERSION=<version> for GitHub Actions.
"""
from __future__ import annotations

import os
import pathlib
import re
import sys


def parse_triple(version: str) -> tuple[int, int, int]:
    # Minimal PEP 440 handling: numeric X.Y.Z only (no pre/post releases).
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version.strip())
    if not match:
        raise SystemExit(f"Version must look like 1.2.3, got: {version!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def bump_triple(
    major: int, minor: int, patch: int, kind: str
) -> tuple[int, int, int]:
    if kind == "patch":
        return major, minor, patch + 1
    if kind == "minor":
        return major, minor + 1, 0
    if kind == "major":
        return major + 1, 0, 0
    raise SystemExit("bump must be patch, minor, or major")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: bump_version.py patch|minor|major")
    kind = sys.argv[1].lower()
    root = pathlib.Path(__file__).resolve().parents[2]
    pyproject = root / "pyproject.toml"
    init_py = root / "src" / "supaship" / "__init__.py"

    text = pyproject.read_text(encoding="utf-8")
    m = re.search(r'^version = "([^"]+)"', text, flags=re.MULTILINE)
    if not m:
        raise SystemExit("could not find version = \"...\" in pyproject.toml")
    current = m.group(1)
    major, minor, patch = parse_triple(current)
    major, minor, patch = bump_triple(major, minor, patch, kind)
    new_version = f"{major}.{minor}.{patch}"

    new_text, n = re.subn(
        r'^version = "[^"]+"',
        f'version = "{new_version}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if n != 1:
        raise SystemExit("failed to replace version in pyproject.toml")
    pyproject.write_text(new_text, encoding="utf-8")

    init_body = init_py.read_text(encoding="utf-8")
    init_new, n = re.subn(
        r'^__version__ = "[^"]+"',
        f'__version__ = "{new_version}"',
        init_body,
        count=1,
        flags=re.MULTILINE,
    )
    if n != 1:
        raise SystemExit("failed to replace __version__ in __init__.py")
    init_py.write_text(init_new, encoding="utf-8")

    gh_env = os.environ.get("GITHUB_ENV")
    if gh_env:
        with open(gh_env, "a", encoding="utf-8") as f:
            f.write(f"NEW_VERSION={new_version}\n")

    print(new_version)


if __name__ == "__main__":
    main()
