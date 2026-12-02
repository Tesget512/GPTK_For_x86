from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.libraries import scan_steam_libraries


class SteamLibraryTests(unittest.TestCase):
    def _write(self, path: pathlib.Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_scans_multiple_libraries_and_deduplicates_appid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "Steam"
            lib1 = pathlib.Path(td) / "Library One"
            lib2 = pathlib.Path(td) / "Library Two"
            self._write(
                root / "config/libraryfolders.vdf",
                f'"libraryfolders" {{ "0" {{ "path" "{root}" }} '
                f'"1" {{ "path" "{lib1}" }} "2" {{ "path" "{lib2}" }} }}',
            )
            for library in (root, lib1):
                (library / "steamapps/common/GameA").mkdir(parents=True)
                self._write(
                    library / "steamapps/appmanifest_100.acf",
                    '"AppState" { "appid" "100" "name" "Game A" '
                    '"installdir" "GameA" "StateFlags" "4" }',
                )
            (lib2 / "steamapps/common/Incomplete").mkdir(parents=True)
            self._write(
                lib2 / "steamapps/appmanifest_200.acf",
                '"AppState" { "appid" "200" "name" "Incomplete" '
                '"installdir" "Incomplete" "StateFlags" "2" }',
            )
            result = scan_steam_libraries(root)
            self.assertEqual([item.appid for item in result.apps], ["100"])
            self.assertEqual(len(result.libraries), 3)
            self.assertEqual(result.apps[0].name, "Game A")
            self.assertEqual(
                result.apps[0].install_path,
                str((root / "steamapps/common/GameA").resolve()),
            )
            self.assertTrue(result.apps[0].installed)

    def test_marks_missing_install_dir_not_installed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "Steam"
            self._write(
                root / "config/libraryfolders.vdf",
                f'"libraryfolders" {{ "0" {{ "path" "{root}" }} }}',
            )
            self._write(
                root / "steamapps/appmanifest_300.acf",
                '"AppState" { "appid" "300" "name" "Missing" '
                '"installdir" "Missing" "StateFlags" "4" }',
            )
            result = scan_steam_libraries(root)
            self.assertEqual(result.apps, ())
            self.assertEqual(result.skipped[0].appid, "300")
            self.assertEqual(result.skipped[0].reason, "install_missing")

    def test_maps_windows_c_drive_library_into_wine_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = pathlib.Path(td) / "Prefixes/Steam"
            drive_c = prefix / "drive_c"
            root = drive_c / "Program Files (x86)/Steam"
            (prefix / "dosdevices").mkdir(parents=True)
            (prefix / "dosdevices/c:").symlink_to(drive_c, target_is_directory=True)
            self._write(
                root / "config/libraryfolders.vdf",
                '"libraryfolders" { "0" { "path" '
                '"C:\\\\Program Files (x86)\\\\Steam" } }',
            )
            (root / "steamapps/common/GameA").mkdir(parents=True)
            self._write(
                root / "steamapps/appmanifest_400.acf",
                '"AppState" { "appid" "400" "name" "Game A" '
                '"installdir" "GameA" "StateFlags" "4" }',
            )
            result = scan_steam_libraries(root)
            self.assertEqual(len(result.libraries), 1)
            self.assertEqual(result.libraries[0].path, root.resolve())
            self.assertEqual([item.appid for item in result.apps], ["400"])


if __name__ == "__main__":
    unittest.main()
