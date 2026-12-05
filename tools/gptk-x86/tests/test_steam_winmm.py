from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.steam_winmm import SteamWinMMProxy


class SteamWinMMProxyTests(unittest.TestCase):
    def _fixture(self, td: str) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
        prefix = pathlib.Path(td) / "Prefixes/Steam"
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
        return prefix, proxy64, proxy32

    def test_deploys_proxy_and_preserves_wine_originals_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            proxy = SteamWinMMProxy(prefix=prefix, proxy64=proxy64, proxy32=proxy32)
            first = proxy.install()
            second = proxy.install()
            system32 = prefix / "drive_c/windows/system32"
            syswow64 = prefix / "drive_c/windows/syswow64"
            self.assertTrue(first["changed"])
            self.assertFalse(second["changed"])
            self.assertEqual((system32 / "winmm.dll").read_bytes(), b"port86-proxy-64")
            self.assertEqual((syswow64 / "winmm.dll").read_bytes(), b"port86-proxy-32")
            self.assertEqual((system32 / "winmm_orig.dll").read_bytes(), b"wine-winmm-64")
            self.assertEqual((syswow64 / "winmm_orig.dll").read_bytes(), b"wine-winmm-32")
            manifest = json.loads((prefix / "drive_c/Port86/steam-winmm-proxy.json").read_text())
            self.assertEqual(manifest["schema"], 1)
            self.assertEqual(manifest["architectures"], ["32", "64"])

    def test_registry_script_scopes_override_to_steamwebhelper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            proxy = SteamWinMMProxy(prefix=prefix, proxy64=proxy64, proxy32=proxy32)
            script = proxy.registry_script()
            self.assertIn(
                r"HKEY_CURRENT_USER\Software\Wine\AppDefaults\steamwebhelper.exe\DllOverrides",
                script,
            )
            self.assertIn('"winmm"="native,builtin"', script)
            self.assertNotIn(r"Software\Wine\DllOverrides", script.split("\n")[0])

    def test_repository_respects_architecture_of_existing_originals(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            proxy = SteamWinMMProxy(prefix=prefix, proxy64=proxy64, proxy32=proxy32)
            result = proxy.install()
            self.assertEqual(result["installed"], ["32", "64"])

    def test_rejects_proxy_without_preserved_wine_original(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            system32 = prefix / "drive_c/windows/system32"
            system32.joinpath("winmm.dll").write_bytes(proxy64.read_bytes())
            with self.assertRaises(RuntimeError):
                SteamWinMMProxy(
                    prefix=prefix,
                    proxy64=proxy64,
                    proxy32=proxy32,
                ).install()

    def test_uninstall_restores_wine_originals(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            proxy = SteamWinMMProxy(prefix=prefix, proxy64=proxy64, proxy32=proxy32)
            proxy.install()
            result = proxy.uninstall()
            system32 = prefix / "drive_c/windows/system32"
            syswow64 = prefix / "drive_c/windows/syswow64"
            self.assertTrue(result["changed"])
            self.assertEqual((system32 / "winmm.dll").read_bytes(), b"wine-winmm-64")
            self.assertEqual((syswow64 / "winmm.dll").read_bytes(), b"wine-winmm-32")
            self.assertFalse((system32 / "winmm_orig.dll").exists())
            self.assertFalse((syswow64 / "winmm_orig.dll").exists())

    def test_missing_second_architecture_proxy_leaves_first_target_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            proxy32.unlink()
            with self.assertRaises(RuntimeError):
                SteamWinMMProxy(
                    prefix=prefix,
                    proxy64=proxy64,
                    proxy32=proxy32,
                ).install()
            self.assertEqual(
                (prefix / "drive_c/windows/system32/winmm.dll").read_bytes(),
                b"wine-winmm-64",
            )

    def test_upgrading_proxy_preserves_original_wine_dll_without_forwarder_loop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            proxy64.write_bytes(b"port86-proxy64-v1\x00winmm_orig.CloseDriver\x00")
            proxy32.write_bytes(b"port86-proxy32-v1\x00winmm_orig.CloseDriver\x00")
            SteamWinMMProxy(prefix=prefix, proxy64=proxy64, proxy32=proxy32).install()

            proxy64_v2 = pathlib.Path(td) / "winmm-proxy64-v2.dll"
            proxy32_v2 = pathlib.Path(td) / "winmm-proxy32-v2.dll"
            proxy64_v2.write_bytes(b"port86-proxy64-v2\x00winmm_orig.CloseDriver\x00")
            proxy32_v2.write_bytes(b"port86-proxy32-v2\x00winmm_orig.CloseDriver\x00")

            result = SteamWinMMProxy(
                prefix=prefix,
                proxy64=proxy64_v2,
                proxy32=proxy32_v2,
            ).install()
            self.assertTrue(result["changed"])
            system32 = prefix / "drive_c/windows/system32"
            syswow64 = prefix / "drive_c/windows/syswow64"
            self.assertEqual((system32 / "winmm_orig.dll").read_bytes(), b"wine-winmm-64")
            self.assertEqual((syswow64 / "winmm_orig.dll").read_bytes(), b"wine-winmm-32")
            self.assertEqual((system32 / "winmm.dll").read_bytes(), proxy64_v2.read_bytes())
            self.assertEqual((syswow64 / "winmm.dll").read_bytes(), proxy32_v2.read_bytes())

    def test_rejects_corrupted_winmm_orig_forwarder_loop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix, proxy64, proxy32 = self._fixture(td)
            system32 = prefix / "drive_c/windows/system32"
            (system32 / "winmm_orig.dll").write_bytes(b"bad\x00winmm_orig.CloseDriver\x00")
            with self.assertRaises(RuntimeError):
                SteamWinMMProxy(
                    prefix=prefix,
                    proxy64=proxy64,
                    proxy32=proxy32,
                ).install()


if __name__ == "__main__":
    unittest.main()
