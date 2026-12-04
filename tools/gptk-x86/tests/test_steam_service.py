from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.paths import PathGuardError
from port86_core.steam import SteamService
from port86_core.steam_policy import CefMode


class SteamServiceTests(unittest.TestCase):
    def _fixture(self, td: str) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
        root = pathlib.Path(td) / "Prefixes"
        prefix = root / "Steam"
        steam = prefix / "drive_c/Program Files (x86)/Steam"
        helper = steam / "bin/cef/cef.win64/steamwebhelper.exe"
        helper.parent.mkdir(parents=True)
        (steam / "steam.exe").write_bytes(b"MZ steam")
        helper.write_bytes(b"MZ vendor helper")
        wrapper64 = pathlib.Path(td) / "wrapper64.exe"
        wrapper32 = pathlib.Path(td) / "wrapper32.exe"
        wrapper64.write_bytes(b"MZ wrapper64")
        wrapper32.write_bytes(b"MZ wrapper32")
        return prefix, wrapper64, wrapper32, helper

    def test_patch_webhelper_is_atomic_idempotent_and_pauses_updates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, helper = self._fixture(td)
            service = SteamService(
                prefix=prefix,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            first = service.patch_webhelper(CefMode.IN_PROCESS_GPU, pause_updates=True)
            second = service.patch_webhelper(CefMode.IN_PROCESS_GPU, pause_updates=True)
            self.assertTrue(first["changed"])
            self.assertFalse(second["changed"])
            self.assertEqual(helper.read_bytes(), b"MZ wrapper64")
            real = helper.with_name("steamwebhelper_real.exe")
            self.assertEqual(real.read_bytes(), b"MZ vendor helper")
            manifest = helper.with_name("port86-helper.json")
            self.assertTrue(manifest.is_file())
            self.assertTrue(service.status()["updates_paused"])

    def test_resume_removes_only_update_inhibitor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, helper = self._fixture(td)
            steam_cfg = helper.parents[3] / "Steam.cfg"
            steam_cfg.write_text("Keep=Me\nBootStrapperInhibitAll=Enable\n", encoding="utf-8")
            service = SteamService(
                prefix=prefix,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            result = service.set_updates_paused(False)
            self.assertTrue(result["changed"])
            self.assertEqual(steam_cfg.read_text(encoding="utf-8"), "Keep=Me\n")

    def test_patch_repairs_after_steam_restores_vendor_helper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, helper = self._fixture(td)
            service = SteamService(
                prefix=prefix,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            service.patch_webhelper(CefMode.IN_PROCESS_GPU)
            helper.write_bytes(b"MZ vendor helper v2")
            helper.with_name("port86-helper.json").unlink()
            result = service.patch_webhelper(CefMode.IN_PROCESS_GPU)
            self.assertTrue(result["changed"])
            self.assertEqual(helper.read_bytes(), b"MZ wrapper64")
            self.assertEqual(
                helper.with_name("steamwebhelper_real.exe").read_bytes(),
                b"MZ vendor helper v2",
            )
            self.assertTrue(
                helper.with_name("steamwebhelper_real.exe.previous").is_file()
            )

    def test_patch_updates_manifest_when_mode_changes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, helper = self._fixture(td)
            service = SteamService(
                prefix=prefix,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            service.patch_webhelper(CefMode.IN_PROCESS_GPU)
            result = service.patch_webhelper(CefMode.DISABLE_GPU_COMPOSITING)
            self.assertTrue(result["changed"])
            manifest = helper.with_name("port86-helper.json")
            self.assertIn(
                '"mode": "disable-gpu-compositing"',
                manifest.read_text(encoding="utf-8"),
            )

    def test_rejects_protected_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            protected = pathlib.Path(td) / "Prefixes/DailyApps"
            protected.mkdir(parents=True)
            with self.assertRaises(PathGuardError):
                SteamService(
                    prefix=protected,
                    wrapper64=pathlib.Path("/tmp/w64"),
                    wrapper32=pathlib.Path("/tmp/w32"),
                )

    def test_existing_install_repairs_winmm_proxy_without_touching_steam_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, helper = self._fixture(td)
            system32 = prefix / "drive_c/windows/system32"
            syswow64 = prefix / "drive_c/windows/syswow64"
            system32.mkdir(parents=True)
            syswow64.mkdir(parents=True)
            (system32 / "winmm.dll").write_bytes(b"wine-winmm-64")
            (syswow64 / "winmm.dll").write_bytes(b"wine-winmm-32")
            proxy64 = pathlib.Path(td) / "winmm-proxy64.dll"
            proxy32 = pathlib.Path(td) / "winmm-proxy32.dll"
            proxy64.write_bytes(b"port86-proxy-64")
            proxy32.write_bytes(b"port86-proxy-32")
            steam_root = helper.parents[3]
            steam_cfg = steam_root / "Steam.cfg"
            steam_cfg.write_text(
                "Keep=Me\nBootStrapperInhibitAll=Enable\n",
                encoding="utf-8",
            )
            original_steam = (steam_root / "steam.exe").read_bytes()
            original_helper = helper.read_bytes()
            commands: list[tuple[str, ...]] = []
            progress_events: list[tuple[str, float]] = []

            def runner(argv, timeout):
                commands.append(tuple(argv))
                return 0, ""

            wine = pathlib.Path(td) / "wine"
            wine.write_text("#!/bin/sh\n", encoding="utf-8")
            service = SteamService(
                prefix=prefix,
                wine=wine,
                runner=runner,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
                proxy64=proxy64,
                proxy32=proxy32,
                progress=lambda phase, value: progress_events.append((phase, value)),
            )
            result = service.install()
            self.assertTrue(result["proxy_installed"])
            self.assertEqual(progress_events[-1][1], 1.0)
            self.assertIn("校验现有 Steam 容器", [event[0] for event in progress_events])
            self.assertEqual((steam_root / "steam.exe").read_bytes(), original_steam)
            self.assertEqual(helper.read_bytes(), original_helper)
            self.assertEqual(steam_cfg.read_text(encoding="utf-8"), "Keep=Me\n")
            self.assertEqual(
                (system32 / "winmm.dll").read_bytes(),
                b"port86-proxy-64",
            )
            self.assertEqual(
                (syswow64 / "winmm.dll").read_bytes(),
                b"port86-proxy-32",
            )
            self.assertTrue(commands)
            self.assertEqual(commands[-1][1:3], ("regedit", "/S"))
            manifest = json.loads(
                (prefix / "drive_c/Port86/steam-winmm-proxy.json").read_text()
            )
            self.assertEqual(manifest["architectures"], ["32", "64"])

    def test_launch_plan_uses_selected_mode_and_appid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, _ = self._fixture(td)
            wine = pathlib.Path(td) / "wine"
            wine.write_text("#!/bin/sh\n", encoding="utf-8")
            service = SteamService(
                prefix=prefix,
                wine=wine,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            plan = service.launch_plan(
                appid="100",
                mode=CefMode.DISABLE_GPU_COMPOSITING,
                language="schinese",
            )
            self.assertEqual(plan.argv[-3:], ("-silent", "-applaunch", "100"))
            self.assertEqual(
                plan.argv[plan.argv.index("-language") + 1],
                "schinese",
            )
            self.assertEqual(plan.env["PORT86_CEF_MODE"], "disable-gpu-compositing")
            self.assertEqual(plan.env["WINEPREFIX"], str(prefix.resolve()))

    def test_launch_plan_pairs_combined_webhelper_and_main_switches(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, _ = self._fixture(td)
            wine = pathlib.Path(td) / "wine"
            wine.write_text("#!/bin/sh\n", encoding="utf-8")
            service = SteamService(
                prefix=prefix,
                wine=wine,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            plan = service.launch_plan(
                appid="100",
                mode=CefMode.IN_PROCESS_DISABLE_GPU,
                language="schinese",
            )
            self.assertEqual(
                plan.argv[2:4],
                (
                    "-cef-disable-gpu",
                    "-cef-disable-gpu-compositing",
                ),
            )
            self.assertEqual(plan.argv[4:8], ("-language", "schinese", "-silent", "-applaunch"))
            self.assertEqual(plan.argv[-1], "100")
            self.assertEqual(
                plan.env["PORT86_CEF_MODE"],
                "in-process-disable-gpu",
            )

    def test_launch_plan_defaults_to_verified_combined_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, _ = self._fixture(td)
            wine = pathlib.Path(td) / "wine"
            wine.write_text("#!/bin/sh\n", encoding="utf-8")
            service = SteamService(
                prefix=prefix,
                wine=wine,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            plan = service.launch_plan()
            self.assertEqual(
                plan.argv[2:4],
                ("-cef-disable-gpu", "-cef-disable-gpu-compositing"),
            )
            self.assertEqual(
                plan.env["PORT86_CEF_MODE"],
                "in-process-disable-gpu",
            )

    def test_scan_games_reads_acf_under_managed_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, wrapper64, wrapper32, helper = self._fixture(td)
            steam = helper.parents[3]
            app_dir = steam / "steamapps/common/Game A"
            app_dir.mkdir(parents=True)
            (steam / "config").mkdir(parents=True, exist_ok=True)
            (steam / "config/libraryfolders.vdf").write_text(
                f'"libraryfolders" {{ "0" {{ "path" "{steam}" }} }}',
                encoding="utf-8",
            )
            (steam / "steamapps/appmanifest_100.acf").write_text(
                '"AppState" { "appid" "100" "name" "Game A" '
                '"installdir" "Game A" "StateFlags" "4" }',
                encoding="utf-8",
            )
            service = SteamService(
                prefix=prefix,
                wrapper64=wrapper64,
                wrapper32=wrapper32,
            )
            result = service.scan_games()
            self.assertEqual([app["appid"] for app in result["apps"]], ["100"])


if __name__ == "__main__":
    unittest.main()
