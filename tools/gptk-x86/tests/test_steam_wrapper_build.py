from __future__ import annotations

import pathlib
import struct
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLCHAIN = ROOT / "toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin"
SOURCE = ROOT / "tools/helpers/steamwebhelper-wrapper.c"


def pe_machine_and_subsystem(path: pathlib.Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data[:2] != b"MZ":
        raise AssertionError("missing MZ header")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_offset : pe_offset + 4] != b"PE\0\0":
        raise AssertionError("missing PE signature")
    machine = struct.unpack_from("<H", data, pe_offset + 4)[0]
    optional = pe_offset + 24
    subsystem = struct.unpack_from("<H", data, optional + 68)[0]
    return machine, subsystem


class SteamWrapperBuildTests(unittest.TestCase):
    def test_wrapper_builds_for_i386_and_x86_64_as_gui_pe(self) -> None:
        self.assertTrue(SOURCE.is_file(), "wrapper source is missing")
        with tempfile.TemporaryDirectory() as td:
            outputs = []
            for triple, machine in (
                ("i686-w64-mingw32", 0x014C),
                ("x86_64-w64-mingw32", 0x8664),
            ):
                output = pathlib.Path(td) / f"{triple}.exe"
                compiler = TOOLCHAIN / f"{triple}-gcc"
                result = subprocess.run(
                    [
                        str(compiler),
                        "-std=c11",
                        "-Os",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-municode",
                        "-mwindows",
                        "-DUNICODE",
                        "-D_UNICODE",
                        str(SOURCE),
                        "-o",
                        str(output),
                        "-lshell32",
                    ],
                    text=True,
                    capture_output=True,
                    timeout=120,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                actual_machine, subsystem = pe_machine_and_subsystem(output)
                self.assertEqual(actual_machine, machine)
                self.assertEqual(subsystem, 2, "wrapper must use Windows GUI subsystem")
                outputs.append(output)
            self.assertEqual(len(outputs), 2)


if __name__ == "__main__":
    unittest.main()
