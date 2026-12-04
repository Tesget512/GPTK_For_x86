from __future__ import annotations

import os
import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLCHAIN = ROOT / "toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin"
ENGINE = (
    pathlib.Path.home()
    / "Library/Application Support/Port86/Engines/11.21/Wine Devel.app"
    / "Contents/Resources/wine"
)
WINE = ENGINE / "bin/wine"
WINESERVER = ENGINE / "bin/wineserver"
PROXY_SOURCE = ROOT / "tools/helpers/winmm_proxy.c"
PROXY_DEF = ROOT / "tools/helpers/winmm_proxy.def"
PROBE_SOURCE = ROOT / "tools/helpers/winmm_dynamic_probe.c"
CONSUMER_SOURCE = ROOT / "tools/helpers/winmm_dynamic_consumer.c"
KERNELBASE_DEF = ROOT / "tools/helpers/kernelbase_import.def"


@unittest.skipUnless(WINE.is_file(), "Gcenx Wine 11.21 is required")
class WinMMDynamicHookTests(unittest.TestCase):
    def _compile(self, argv: list[str]) -> None:
        result = subprocess.run(
            argv,
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def _read_hook_log(self, path: pathlib.Path) -> str:
        if not path.is_file():
            return "<hook log missing>"
        raw = path.read_bytes()
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return raw.decode("utf-16")
        if len(raw) >= 4 and raw[1::2].startswith(b"\x00\x00"):
            return raw.decode("utf-16-le")
        return raw.decode("utf-8", errors="replace")

    def _assert_dynamic_hook(
        self,
        *,
        compiler_triple: str,
        dlltool_machine: str,
        windows_subdir: str,
        cef_subdir: str,
    ) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = pathlib.Path(td) / "prefix"
            prefix.mkdir()
            env = dict(os.environ)
            env.update(
                {
                    "WINEPREFIX": str(prefix),
                    "WINEARCH": "win64",
                    "WINEDEBUG": os.environ.get("PORT86_TEST_WINEDEBUG", "-all"),
                }
            )
            try:
                boot = subprocess.run(
                    [str(WINE), "wineboot", "--init"],
                    env=env,
                    text=True,
                    capture_output=True,
                    timeout=120,
                )
                self.assertEqual(boot.returncode, 0, boot.stderr)

                windows = prefix / "drive_c/windows"
                system_dlls = windows / windows_subdir
                original = system_dlls / "winmm.dll"
                self.assertTrue(original.is_file())
                original.replace(system_dlls / "winmm_orig.dll")

                self._compile(
                    [
                        str(TOOLCHAIN / f"{compiler_triple}-gcc"),
                        "-std=c11",
                        "-Os",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-shared",
                        "-DUNICODE",
                        "-D_UNICODE",
                        str(PROXY_SOURCE),
                        str(PROXY_DEF),
                        "-o",
                        str(system_dlls / "winmm.dll"),
                        "-Wl,--no-insert-timestamp",
                    ]
                )

                test_dir = prefix / f"drive_c/Steam/bin/cef/{cef_subdir}"
                test_dir.mkdir(parents=True)
                consumer = test_dir / "winmm_dynamic_consumer.dll"
                probe = test_dir / "steamwebhelper.exe"
                kernelbase_import = pathlib.Path(td) / "libkernelbase_import.a"
                self._compile(
                    [
                        str(TOOLCHAIN / "llvm-dlltool"),
                        "-m",
                        dlltool_machine,
                        "-d",
                        str(KERNELBASE_DEF),
                        "-l",
                        str(kernelbase_import),
                    ]
                )
                self._compile(
                    [
                        str(TOOLCHAIN / f"{compiler_triple}-gcc"),
                        "-std=c11",
                        "-Os",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-shared",
                        "-DUNICODE",
                        "-D_UNICODE",
                        str(CONSUMER_SOURCE),
                        "-o",
                        str(consumer),
                        str(kernelbase_import),
                        "-Wl,--no-insert-timestamp",
                    ]
                )
                self._compile(
                    [
                        str(TOOLCHAIN / f"{compiler_triple}-gcc"),
                        "-std=c11",
                        "-Os",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-DUNICODE",
                        "-D_UNICODE",
                        "-municode",
                        "-mconsole",
                        str(PROBE_SOURCE),
                        "-o",
                        str(probe),
                        "-lwinmm",
                        "-Wl,--no-insert-timestamp",
                    ]
                )

                output = prefix / "drive_c/Port86/winmm-dynamic-hook.txt"
                output.parent.mkdir(parents=True, exist_ok=True)
                run_env = dict(env)
                run_env["WINEDLLOVERRIDES"] = "winmm=native,builtin"
                run = subprocess.run(
                    [
                        str(WINE),
                        rf"C:\Steam\bin\cef\{cef_subdir}\steamwebhelper.exe",
                        r"C:\Port86\winmm-dynamic-hook.txt",
                        r"winmm_dynamic_consumer.dll",
                    ],
                    env=run_env,
                    text=True,
                    capture_output=True,
                    timeout=45,
                )
                hook_log = prefix / "drive_c/Port86/steam-winmm-hook.log"
                hook_text = self._read_hook_log(hook_log)
                text = (
                    output.read_text(encoding="utf-8")
                    if output.is_file()
                    else "<probe output missing>"
                )
                diagnostics = (
                    f"rc={run.returncode}\nstdout={run.stdout}\nstderr={run.stderr}"
                    f"\n{text}\n--- hook log ---\n{hook_text}"
                )
                self.assertEqual(run.returncode, 0, diagnostics)
                self.assertIn("hooks=installed", hook_text, diagnostics)
                self.assertIn("exe_command_line=", text)
                self.assertIn("dynamic_command_line=", text)
                dynamic_line = next(
                    line
                    for line in text.splitlines()
                    if line.startswith("dynamic_command_line=")
                )
                self.assertIn("--in-process-gpu", dynamic_line, diagnostics)
            finally:
                subprocess.run(
                    [str(WINESERVER), "-k"],
                    env=env,
                    text=True,
                    capture_output=True,
                    timeout=20,
                    check=False,
                )

    def test_dynamically_loaded_consumer_observes_inline_hook_64(self) -> None:
        self._assert_dynamic_hook(
            compiler_triple="x86_64-w64-mingw32",
            dlltool_machine="i386:x86-64",
            windows_subdir="system32",
            cef_subdir="cef.win64",
        )

    def test_dynamically_loaded_consumer_observes_inline_hook_32(self) -> None:
        self._assert_dynamic_hook(
            compiler_triple="i686-w64-mingw32",
            dlltool_machine="i386",
            windows_subdir="syswow64",
            cef_subdir="cef.win7",
        )


if __name__ == "__main__":
    unittest.main()
