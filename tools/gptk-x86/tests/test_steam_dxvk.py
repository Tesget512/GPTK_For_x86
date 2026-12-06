from __future__ import annotations

import importlib.machinery
import importlib.util
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.paths import PathGuardError
from port86_core.steam import SteamService
from port86_core.steam_dxvk import (
    STEAM_DXVK_DLLS,
    WINE_BUILTIN_SIGNATURE,
    SteamDxvkIsolation,
    locate_dxvk_and_dxgi_sources,
    strip_wine_builtin_tag,
)


def _fake_builtin_pe(payload: bytes) -> bytes:
    header = bytearray(0x80)
    header[:2] = b"MZ"
    header[0x40 : 0x40 + len(WINE_BUILTIN_SIGNATURE)] = WINE_BUILTIN_SIGNATURE
    return bytes(header) + payload


def _load_gptk_module():
    loader = importlib.machinery.SourceFileLoader("gptk_x86_mod", str(ROOT / "gptk-x86"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class SteamDxvkIsolationTests(unittest.TestCase):
    def test_strip_wine_builtin_tag_clears_dos_stub_marker_without_changing_size(self) -> None:
        raw = _fake_builtin_pe(b"DXVK-PAYLOAD")
        stripped = strip_wine_builtin_tag(raw)
        self.assertEqual(len(stripped), len(raw))
        self.assertEqual(stripped[:2], b"MZ")
        self.assertEqual(stripped[0x40 : 0x40 + len(WINE_BUILTIN_SIGNATURE)], b"\x00" * len(WINE_BUILTIN_SIGNATURE))
        self.assertTrue(stripped.endswith(b"DXVK-PAYLOAD"))
        self.assertEqual(strip_wine_builtin_tag(stripped), stripped)

    def test_locate_sources_supports_layers_and_winecx_frameworks_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            wine_root = root / "winecx" / "engine"
            (wine_root / "lib/wine/x86_64-windows").mkdir(parents=True)
            (wine_root / "lib/wine/x86_64-windows/dxgi.dll").write_bytes(_fake_builtin_pe(b"stock-dxgi"))

            fw_dxvk = root / "winecx" / "frameworks/renderer/dxvk/wine/x86_64-windows"
            fw_dxvk.mkdir(parents=True)
            (fw_dxvk / "d3d11.dll").write_bytes(_fake_builtin_pe(b"fw-d3d11"))
            (fw_dxvk / "d3d10core.dll").write_bytes(_fake_builtin_pe(b"fw-d3d10"))

            found = locate_dxvk_and_dxgi_sources(wine_root=wine_root, layers_dir=root / "empty-layers")
            self.assertIsNotNone(found)
            self.assertEqual(found["d3d11.dll"], (fw_dxvk / "d3d11.dll").resolve())
            self.assertEqual(found["dxgi.dll"], (wine_root / "lib/wine/x86_64-windows/dxgi.dll").resolve())

            layers_dxvk = root / "layers/dxvk/x86_64-windows"
            layers_dxvk.mkdir(parents=True)
            (layers_dxvk / "d3d11.dll").write_bytes(_fake_builtin_pe(b"layer-d3d11"))
            (layers_dxvk / "d3d10core.dll").write_bytes(_fake_builtin_pe(b"layer-d3d10"))
            found_layer = locate_dxvk_and_dxgi_sources(wine_root=wine_root, layers_dir=root / "layers")
            self.assertEqual(found_layer["d3d11.dll"], (layers_dxvk / "d3d11.dll").resolve())

    def test_install_idempotency_and_uninstall_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            prefix = root / "Prefixes/DailyApps"
            cef64 = prefix / "drive_c/Program Files (x86)/Steam/bin/cef/cef.win64"
            cef64.mkdir(parents=True)
            (cef64 / "steamwebhelper.exe").write_bytes(b"MZ" + b"\x00" * 64)
            steam_root = prefix / "drive_c/Program Files (x86)/Steam"
            (steam_root / "steam.exe").write_bytes(b"MZ" + b"\x00" * 64)

            src = root / "src"
            src.mkdir()
            sources = {}
            for name in STEAM_DXVK_DLLS:
                p = src / name
                p.write_bytes(_fake_builtin_pe(name.encode("ascii")))
                sources[name] = p

            iso = SteamDxvkIsolation(prefix=prefix, steam_root=steam_root, sources=sources)
            first = iso.install(include_winmm=False)
            self.assertTrue(first["ok"])
            self.assertTrue(first["changed"])
            self.assertTrue(SteamDxvkIsolation.is_installed(prefix))
            for name in STEAM_DXVK_DLLS:
                installed_bytes = (cef64 / name).read_bytes()
                self.assertNotIn(WINE_BUILTIN_SIGNATURE, installed_bytes)

            reg_text = pathlib.Path(str(first["registry_script"])).read_text(encoding="utf-16")
            self.assertIn('"d3d11"="native,builtin"', reg_text)
            self.assertIn('"d3d10core"="native,builtin"', reg_text)
            self.assertIn('"dxgi"="native,builtin"', reg_text)
            self.assertIn('"winmm"=-', reg_text)

            second = iso.install(include_winmm=False)
            self.assertFalse(second["changed"])

            removed = SteamDxvkIsolation.uninstall(prefix)
            self.assertTrue(removed["changed"])
            self.assertFalse(SteamDxvkIsolation.is_installed(prefix))
            for name in STEAM_DXVK_DLLS:
                self.assertFalse((cef64 / name).exists())

    def test_refuses_crossover_protected_paths(self) -> None:
        with self.assertRaises(PathGuardError):
            SteamDxvkIsolation(
                prefix="/Applications/CrossOver.app/Contents/SharedSupport",
                steam_root="/tmp/steam",
                sources={},
            )

    def test_detect_app_local_proxy_overrides_finds_native_winmm_and_skips_builtin_or_steam(self) -> None:
        mod = _load_gptk_module()
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            drive_c = root / "drive_c"
            game_dir = drive_c / "Port86Apps/VN"
            game_dir.mkdir(parents=True)
            (game_dir / "game.exe").write_bytes(b"MZ" + b"\x00" * 64)
            (game_dir / "winmm.dll").write_bytes(b"MZ" + b"\x00" * 128)
            (game_dir / "uif_config.json").write_text("{}", encoding="utf-8")

            ov = mod._detect_app_local_proxy_overrides(
                "C:\\Port86Apps\\VN\\game.exe",
                drive_c=drive_c,
                cwd=game_dir,
            )
            self.assertEqual(ov, {"winmm": "n,b"})

            # Wine builtin PE in exe dir must NOT trigger native override
            (game_dir / "winmm.dll").write_bytes(_fake_builtin_pe(b"builtin"))
            self.assertEqual(
                mod._detect_app_local_proxy_overrides("C:\\Port86Apps\\VN\\game.exe", drive_c=drive_c),
                {},
            )

            # steam.exe must never trigger app-local proxy auto-override
            steam_dir = drive_c / "Steam"
            steam_dir.mkdir(parents=True)
            (steam_dir / "steam.exe").write_bytes(b"MZ" + b"\x00" * 64)
            (steam_dir / "winmm.dll").write_bytes(b"MZ" + b"\x00" * 128)
            self.assertEqual(
                mod._detect_app_local_proxy_overrides("C:\\Steam\\steam.exe", drive_c=drive_c),
                {},
            )

    def test_steam_service_launch_plan_omits_cef_flags_when_dxvk_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            prefix = root / "Prefixes/Steam"
            steam_root = prefix / "drive_c/Program Files (x86)/Steam"
            cef64 = steam_root / "bin/cef/cef.win64"
            cef64.mkdir(parents=True)
            (steam_root / "steam.exe").write_bytes(b"MZ" + b"\x00" * 64)
            (cef64 / "steamwebhelper.exe").write_bytes(b"MZ" + b"\x00" * 64)
            wine = root / "wine"
            wine.write_text("#!/bin/sh\n", encoding="utf-8")

            src = root / "src"
            src.mkdir()
            sources = {}
            for name in STEAM_DXVK_DLLS:
                p = src / name
                p.write_bytes(_fake_builtin_pe(name.encode("ascii")))
                sources[name] = p

            SteamDxvkIsolation(prefix=prefix, steam_root=steam_root, sources=sources).install()
            service = SteamService(
                prefix=prefix,
                wine=wine,
                wrapper64=root / "w64",
                wrapper32=root / "w32",
            )
            plan = service.launch_plan(appid="3132990")
            self.assertNotIn("-cef-disable-gpu", plan.argv)
            self.assertNotIn("-cef-disable-gpu-compositing", plan.argv)
            self.assertNotIn("PORT86_CEF_MODE", plan.env)
            self.assertEqual(plan.argv[-2:], ("-applaunch", "3132990"))


if __name__ == "__main__":
    unittest.main()
