from __future__ import annotations

import pathlib
import struct
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLCHAIN = ROOT / "toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin"
SOURCE = ROOT / "tools/helpers/port86-wow64-probe.c"


class Wow64ProbeBuildTests(unittest.TestCase):
    def test_probe_is_i386_console_and_contains_marker(self) -> None:
        self.assertTrue(SOURCE.is_file(), "WoW64 probe source is missing")
        with tempfile.TemporaryDirectory() as td:
            output = pathlib.Path(td) / "probe.exe"
            result = subprocess.run(
                [
                    str(TOOLCHAIN / "i686-w64-mingw32-gcc"),
                    "-std=c11",
                    "-Os",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-municode",
                    "-mconsole",
                    "-DUNICODE",
                    "-D_UNICODE",
                    str(SOURCE),
                    "-o",
                    str(output),
                ],
                text=True,
                capture_output=True,
                timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            data = output.read_bytes()
            pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
            self.assertEqual(struct.unpack_from("<H", data, pe_offset + 4)[0], 0x014C)
            optional = pe_offset + 24
            self.assertEqual(struct.unpack_from("<H", data, optional + 68)[0], 3)
            self.assertIn("PORT86_WOW64=1".encode("utf-16-le"), data)


if __name__ == "__main__":
    unittest.main()
