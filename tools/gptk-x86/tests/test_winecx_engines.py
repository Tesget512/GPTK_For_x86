from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI_PATH = ROOT / "gptk-x86"


def _load_cli():
    loader = importlib.machinery.SourceFileLoader("gptk_x86_cli_winecx", str(CLI_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = mod
    loader.exec_module(mod)
    return mod


def _make_mock_wine_tree(root: pathlib.Path, *, include_frameworks: bool = False) -> pathlib.Path:
    engine_root = root / "engine" if include_frameworks else root
    (engine_root / "bin").mkdir(parents=True, exist_ok=True)
    (engine_root / "lib/wine/x86_64-windows").mkdir(parents=True, exist_ok=True)
    (engine_root / "lib/wine/x86_64-unix").mkdir(parents=True, exist_ok=True)
    for bname in ("wine", "wineserver"):
        p = engine_root / "bin" / bname
        p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        p.chmod(0o755)
    (engine_root / "lib/wine/x86_64-unix/ntdll.so").write_bytes(b"ntdll")
    (engine_root / "lib/wine/x86_64-windows/d3d12.dll").write_bytes(b"orig-d3d12")
    if include_frameworks:
        fw = root / "frameworks"
        (fw / "GStreamer.framework/Versions/1.0/lib/gstreamer-1.0").mkdir(parents=True, exist_ok=True)
        (fw / "libgnutls.30.dylib").write_bytes(b"gnutls")
    return engine_root


class WineCXEngineTests(unittest.TestCase):
    def test_catalog_contains_pinned_open_source_winecx(self) -> None:
        cli = _load_cli()
        self.assertGreaterEqual(len(cli.WINECX_CATALOG), 1)
        entry = cli.WINECX_CATALOG[0]
        self.assertEqual(entry["flavor"], "winecx")
        self.assertEqual(entry["license"], "LGPL-2.1+")
        self.assertEqual(len(entry["sha256"]), 64)
        self.assertEqual(len(entry["frameworks_sha256"]), 64)
        self.assertTrue(entry["url"].startswith("https://github.com/"))
        self.assertNotIn("/Applications/CrossOver.app", entry["url"])

    def test_discovery_classifies_winecx_vs_gcenx_and_default_ordering(self) -> None:
        cli = _load_cli()
        with tempfile.TemporaryDirectory() as td:
            support = pathlib.Path(td) / "Port86"
            engines_dir = support / "Engines"
            default_file = support / "default-engine.json"

            # Gcenx-style .app inside version folder
            gcenx_app = engines_dir / "11.21" / "Wine Devel.app"
            gcenx_wine = gcenx_app / "Contents/Resources/wine"
            _make_mock_wine_tree(gcenx_wine, include_frameworks=False)

            # Open-source WineCX bundle (engine/ + frameworks/ + metadata)
            cx_bundle = engines_dir / "winecx-26.3-r35"
            cx_wine = _make_mock_wine_tree(cx_bundle, include_frameworks=True)
            (cx_bundle / cli.PORT86_ENGINE_META_NAME).write_text(
                json.dumps(
                    {
                        "flavor": "winecx",
                        "id": "winecx-26.3-r35",
                        "display_name": "WineCX 26.3 (CrossOver-FOSS)",
                        "version": "11.0-cx26.3-r35",
                        "license": "LGPL-2.1+",
                        "sha256": "a" * 64,
                    }
                ),
                encoding="utf-8",
            )

            with (
                mock.patch.object(cli, "PORT86_SUPPORT_DIR", support),
                mock.patch.object(cli, "PORT86_ENGINES_DIR", engines_dir),
                mock.patch.object(cli, "PORT86_DEFAULT_ENGINE_FILE", default_file),
                mock.patch.object(cli.shutil, "which", return_value=None),
            ):
                found = [e for e in cli.discover_standalone_wines() if e["source"] == "port86-engines"]
                self.assertEqual(len(found), 2)
                # Without explicit default, winecx sorts before gcenx
                self.assertEqual(found[0]["flavor"], "winecx")
                self.assertTrue(found[0]["recommended"])
                self.assertIsNotNone(found[0]["frameworks_dir"])
                self.assertEqual(found[1]["flavor"], "gcenx")
                self.assertFalse(found[1]["recommended"])

                # Setting gcenx as explicit default moves it to first slot
                cli.set_default_wine_root(str(gcenx_app))
                self.assertEqual(cli.get_default_wine_root(), str(gcenx_wine.resolve()))
                found_after = [e for e in cli.discover_standalone_wines() if e["source"] == "port86-engines"]
                self.assertEqual(found_after[0]["wine_root"], str(gcenx_wine.resolve()))
                self.assertTrue(found_after[0]["is_default"])
                self.assertFalse(found_after[1]["is_default"])

                # normalize_wine_root unwraps bundle dir -> engine/
                self.assertEqual(cli.normalize_wine_root(cx_bundle), cx_wine.resolve())

    def test_frameworks_env_and_overlay_compatibility(self) -> None:
        cli = _load_cli()
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            cx_bundle = base / "winecx-26.3-r35"
            cx_wine = _make_mock_wine_tree(cx_bundle, include_frameworks=True)

            env: dict[str, str] = {}
            dyld_paths: list[str] = []
            added = cli._apply_wine_frameworks_env(cx_wine, env, dyld_paths)
            self.assertIn("DYLD_FALLBACK_FRAMEWORK_PATH", added)
            self.assertIn("GST_PLUGIN_PATH", added)
            self.assertIn(str((cx_bundle / "frameworks").resolve()), dyld_paths)
            self.assertEqual(
                env["DYLD_FALLBACK_FRAMEWORK_PATH"],
                str((cx_bundle / "frameworks").resolve()),
            )

            # Verify ensure_wine_overlay works cleanly over WineCX engine tree
            rt = base / "runtime"
            (rt / "x86_64-windows").mkdir(parents=True)
            (rt / "x86_64-unix").mkdir(parents=True)
            for dll in cli.WINDOWS_DLLS:
                (rt / "x86_64-windows" / dll).write_bytes(b"d3dmetal-dll")
            (rt / "x86_64-unix/winemetal.so").write_bytes(b"winemetal-so")

            overlay_root = base / "overlays"
            with mock.patch.object(cli, "wine_overlay_path", return_value=overlay_root / "ov1"):
                ov = cli.ensure_wine_overlay(cx_wine, rt)
                self.assertTrue((ov / "bin/wine").is_file())
                self.assertTrue((ov / "lib/wine/x86_64-unix/winemetal.so").is_file())
                self.assertEqual(
                    (ov / "lib/wine/x86_64-windows/d3d12.dll").resolve(),
                    (rt / "x86_64-windows/d3d12.dll").resolve(),
                )
                # Source WineCX tree must stay untouched
                self.assertEqual((cx_wine / "lib/wine/x86_64-windows/d3d12.dll").read_bytes(), b"orig-d3d12")

    def test_install_winecx_verifies_sha256_and_extracts_cleanly(self) -> None:
        cli = _load_cli()
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            support = base / "Port86"
            engines_dir = support / "Engines"
            default_file = support / "default-engine.json"

            # Build synthetic WineCX tar.gz
            src_tree = base / "src"
            _make_mock_wine_tree(src_tree, include_frameworks=True)
            archive_path = base / "mock-winecx.tar.gz"
            with tarfile.open(archive_path, "w:gz") as tf:
                tf.add(src_tree / "engine", arcname="engine")
            good_sha = hashlib.sha256(archive_path.read_bytes()).hexdigest()

            fake_catalog = (
                {
                    "id": "winecx-test",
                    "flavor": "winecx",
                    "name": "WineCX Test",
                    "version": "11.0-test",
                    "tag": "test-tag",
                    "license": "LGPL-2.1+",
                    "recommended": True,
                    "arch": "x86_64",
                    "url": "https://example.invalid/mock.tar.gz",
                    "sha256": good_sha,
                    "size": archive_path.stat().st_size,
                    "frameworks_url": None,
                    "frameworks_sha256": None,
                    "frameworks_size": 0,
                },
            )

            with (
                mock.patch.object(cli, "PORT86_SUPPORT_DIR", support),
                mock.patch.object(cli, "PORT86_ENGINES_DIR", engines_dir),
                mock.patch.object(cli, "PORT86_DEFAULT_ENGINE_FILE", default_file),
                mock.patch.object(cli, "WINECX_CATALOG", fake_catalog),
            ):
                res = cli.install_winecx_engine("winecx-test", archive=archive_path, set_default=True)
                self.assertTrue(res["ok"])
                self.assertEqual(res["sha256"], good_sha)
                self.assertTrue(res["is_default"])
                self.assertTrue((engines_dir / "winecx-test" / cli.PORT86_ENGINE_META_NAME).is_file())

                # Corrupted archive must fail SHA-256 verification
                bad_archive = base / "corrupt.tar.gz"
                bad_archive.write_bytes(b"corrupted-bytes")
                with self.assertRaises(SystemExit):
                    cli.install_winecx_engine("winecx-test", archive=bad_archive, set_default=False)

    def test_engines_catalog_cli_json(self) -> None:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        res = subprocess.run(
            [sys.executable, str(CLI_PATH), "engines", "catalog", "--json"],
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertIn("catalog", payload)
        self.assertEqual(payload["catalog"][0]["id"], "winecx-26.3-r35")
        self.assertEqual(payload["catalog"][0]["flavor"], "winecx")


if __name__ == "__main__":
    unittest.main()
