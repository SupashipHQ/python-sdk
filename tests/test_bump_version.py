from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_SCRIPT = _REPO / ".github" / "scripts" / "bump_version.py"


class TestBumpVersionScript(unittest.TestCase):
    def test_patch_bump_updates_files(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "src" / "supaship"
            pkg.mkdir(parents=True)
            script_dst = root / ".github" / "scripts"
            script_dst.mkdir(parents=True)
            script_dst.joinpath("bump_version.py").write_text(
                _SCRIPT.read_text(encoding="utf-8"), encoding="utf-8"
            )
            root.joinpath("pyproject.toml").write_text(
                'version = "1.2.3"\n', encoding="utf-8"
            )
            pkg.joinpath("__init__.py").write_text(
                '__version__ = "1.2.3"\n', encoding="utf-8"
            )
            subprocess.run(
                [sys.executable, str(script_dst / "bump_version.py"), "patch"],
                cwd=str(root),
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn('version = "1.2.4"', root.joinpath("pyproject.toml").read_text())
            self.assertIn(
                '__version__ = "1.2.4"',
                pkg.joinpath("__init__.py").read_text(),
            )


if __name__ == "__main__":
    unittest.main()
