from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.paths import PathGuardError, resolve_managed_path


class ManagedPathTests(unittest.TestCase):
    def test_accepts_path_below_managed_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "managed"
            target = root / "Steam" / "drive_c"
            target.mkdir(parents=True)
            self.assertEqual(resolve_managed_path(target, root), target.resolve())

    def test_rejects_protected_daily_apps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "Prefixes"
            target = root / "DailyApps" / "drive_c"
            target.mkdir(parents=True)
            with self.assertRaises(PathGuardError):
                resolve_managed_path(target, root)

    def test_rejects_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "managed"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            (root / "escape").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(PathGuardError):
                resolve_managed_path(root / "escape" / "drive_c", root)

    def test_rejects_crossover_and_formal_steam_paths(self) -> None:
        protected = [
            pathlib.Path("/Applications/CrossOver.app"),
            pathlib.Path.home() / "Library/Application Support/CrossOver/Bottles/Steam",
        ]
        for target in protected:
            with self.assertRaises(PathGuardError):
                resolve_managed_path(target, pathlib.Path("/tmp"))

    def test_resolves_new_child_without_existing_leaf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "managed"
            root.mkdir()
            result = resolve_managed_path(root / "future" / "child", root)
            self.assertEqual(result, (root / "future" / "child").resolve())


if __name__ == "__main__":
    unittest.main()
