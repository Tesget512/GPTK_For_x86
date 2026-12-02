from __future__ import annotations

import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLCHAIN = ROOT / "toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin"
SOURCE = ROOT / "tools/helpers/winmm_proxy.c"
DEF = ROOT / "tools/helpers/winmm_proxy.def"


def _proxy_exports(path: pathlib.Path) -> dict[int, str | None]:
    result = subprocess.run(
        [str(TOOLCHAIN / "llvm-objdump"), "-p", str(path)],
        text=True,
        capture_output=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    exports: dict[int, str | None] = {}
    in_exports = False
    for line in result.stdout.splitlines():
        if line.strip() == "Export Table:":
            in_exports = True
            continue
        if in_exports and line.startswith("Import Table:"):
            break
        parts = line.split()
        if in_exports and len(parts) >= 2 and parts[0].isdigit():
            ordinal = int(parts[0])
            if parts[1].startswith("0x"):
                if len(parts) >= 3 and not parts[2].startswith("("):
                    exports[ordinal] = parts[2]
                else:
                    exports[ordinal] = None
            elif not parts[1].startswith("("):
                exports[ordinal] = parts[1]
    return exports


class WinMMProxyBuildTests(unittest.TestCase):
    def test_proxy_exports_full_winmm_surface_for_both_architectures(self) -> None:
        self.assertTrue(SOURCE.is_file(), "winmm proxy source is missing")
        self.assertTrue(DEF.is_file(), "winmm proxy definition is missing")
        required = {
            "CloseDriver",
            "PlaySoundW",
            "midiOutShortMsg",
            "timeBeginPeriod",
            "waveOutWrite",
        }
        with tempfile.TemporaryDirectory() as td:
            for triple in ("i686-w64-mingw32", "x86_64-w64-mingw32"):
                output = pathlib.Path(td) / f"{triple}-winmm.dll"
                result = subprocess.run(
                    [
                        str(TOOLCHAIN / f"{triple}-gcc"),
                        "-std=c11",
                        "-Os",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-shared",
                        "-DUNICODE",
                        "-D_UNICODE",
                        str(SOURCE),
                        str(DEF),
                        "-o",
                        str(output),
                        "-Wl,--no-insert-timestamp",
                    ],
                    text=True,
                    capture_output=True,
                    timeout=120,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                exports = _proxy_exports(output)
                self.assertEqual(len(exports), 189)
                self.assertEqual(sorted(exports), list(range(2, 191)))
                self.assertTrue(required.issubset(set(exports.values())))
                self.assertEqual(
                    sum(name is not None for name in exports.values()),
                    186,
                )
                imports = subprocess.run(
                    [str(TOOLCHAIN / "llvm-objdump"), "-p", str(output)],
                    text=True,
                    capture_output=True,
                    timeout=30,
                ).stdout.lower()
                self.assertIn(
                    "closedriver (forwarded to winmm_orig.closedriver)",
                    imports,
                )


if __name__ == "__main__":
    unittest.main()
