from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.steam_state import SteamCfgState


class SteamCfgTests(unittest.TestCase):
    def test_apply_pause_preserves_unrelated_lines_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "Steam.cfg"
            path.write_text("BootStrapperForceSelfUpdate=Disable\n# keep\n", encoding="utf-8")
            first = SteamCfgState.apply(path, paused=True)
            second = SteamCfgState.apply(path, paused=True)
            self.assertTrue(first.changed)
            self.assertFalse(second.changed)
            self.assertTrue(second.paused)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("BootStrapperInhibitAll=Enable"), 1)
            self.assertIn("BootStrapperForceSelfUpdate=Disable", text)
            self.assertIn("# keep", text)

    def test_resume_removes_only_inhibitor(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "Steam.cfg"
            path.write_text(
                "BootStrapperInhibitAll=Enable\nBootStrapperForceSelfUpdate=Disable\n",
                encoding="utf-8",
            )
            result = SteamCfgState.apply(path, paused=False)
            self.assertTrue(result.changed)
            self.assertFalse(result.paused)
            self.assertEqual(
                path.read_text(encoding="utf-8"),
                "BootStrapperForceSelfUpdate=Disable\n",
            )

    def test_reads_disabled_or_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "Steam.cfg"
            self.assertFalse(SteamCfgState.read(path).paused)
            path.write_text("BootStrapperInhibitAll=Disable\n", encoding="utf-8")
            self.assertFalse(SteamCfgState.read(path).paused)


if __name__ == "__main__":
    unittest.main()
