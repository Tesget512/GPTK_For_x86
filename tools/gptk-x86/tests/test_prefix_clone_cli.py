from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[3]
CLI = ROOT / "tools/gptk-x86/gptk-x86"


class PrefixCloneCLITests(unittest.TestCase):
    def test_clone_reports_elapsed_time_and_cow_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            source = pathlib.Path(td) / "Source"
            (source / "drive_c/windows/system32").mkdir(parents=True)
            (source / "system.reg").write_text("REGEDIT4\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(CLI),
                    "prefix",
                    "clone",
                    "--source",
                    str(source),
                    "--name",
                    "Clone",
                    "--json",
                ],
                text=True,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["cow_used"])
            self.assertIsInstance(payload["elapsed_ms"], int)
            self.assertGreaterEqual(payload["elapsed_ms"], 0)
            self.assertTrue(pathlib.Path(payload["dest"]).is_dir())


if __name__ == "__main__":
    unittest.main()
