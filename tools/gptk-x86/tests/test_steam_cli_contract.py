from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
CLI = ROOT / "tools/gptk-x86/gptk-x86"


class SteamCLIContractTests(unittest.TestCase):
    def test_port86_data_dir_overrides_managed_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            custom = pathlib.Path(td) / "isolated-data"
            env = dict(os.environ)
            env["PORT86_DATA_DIR"] = str(custom)
            result = subprocess.run(
                [sys.executable, str(CLI), "prefix", "list", "--json"],
                env=env,
                text=True,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(
                payload["prefixes_dir"],
                str(custom / "Prefixes"),
            )

    def test_help_exposes_steam_command(self) -> None:
        result = subprocess.run(
            [sys.executable, str(CLI), "--help"],
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("steam", result.stdout)

    def test_scan_games_emits_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = pathlib.Path(td) / "Prefixes/Steam"
            steam = prefix / "drive_c/Program Files (x86)/Steam"
            app = steam / "steamapps/common/Game A"
            app.mkdir(parents=True)
            (steam / "steam.exe").write_bytes(b"MZ")
            (steam / "config").mkdir(parents=True)
            (steam / "config/libraryfolders.vdf").write_text(
                f'"libraryfolders" {{ "0" {{ "path" "{steam}" }} }}',
                encoding="utf-8",
            )
            (steam / "steamapps/appmanifest_100.acf").write_text(
                '"AppState" { "appid" "100" "name" "Game A" '
                '"installdir" "Game A" "StateFlags" "4" }',
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(CLI),
                    "steam",
                    "scan-games",
                    "--prefix",
                    str(prefix),
                    "--json",
                ],
                text=True,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual([item["appid"] for item in payload["apps"]], ["100"])

    def test_status_emits_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = pathlib.Path(td) / "Prefixes/Steam"
            steam = prefix / "drive_c/Program Files (x86)/Steam"
            steam.mkdir(parents=True)
            (steam / "steam.exe").write_bytes(b"MZ")
            result = subprocess.run(
                [
                    sys.executable,
                    str(CLI),
                    "steam",
                    "status",
                    "--prefix",
                    str(prefix),
                    "--json",
                ],
                text=True,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["installed"])
            self.assertEqual(payload["patched_helpers"], 0)

    def test_cli_import_does_not_write_bytecode_into_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle = pathlib.Path(td) / "bin"
            bundle.mkdir()
            shutil.copy2(CLI, bundle / "gptk-x86")
            shutil.copytree(
                CLI.parent / "port86_core",
                bundle / "port86_core",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            result = subprocess.run(
                [sys.executable, str(bundle / "gptk-x86"), "--help"],
                text=True,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                list((bundle / "port86_core").rglob("__pycache__")),
                [],
            )

    def test_steam_launch_detaches_from_lifetime_of_steam_children(self) -> None:
        source = CLI.read_text(encoding="utf-8")
        self.assertIn("start_new_session=True", source)
        self.assertIn("steam-launch.log", source)
        self.assertIn('"launcher_pid": child.pid', source)
        self.assertNotIn("rc = cmd_run(run_args)", source)


if __name__ == "__main__":
    unittest.main()
