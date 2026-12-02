from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.steam_policy import (
    CefMode,
    main_process_arguments,
    wrapper_arguments,
)


class SteamPolicyTests(unittest.TestCase):
    def test_ladder_order_matches_approved_plan(self) -> None:
        self.assertEqual(
            tuple(CefMode),
            (
                CefMode.IN_PROCESS_DISABLE_GPU,
                CefMode.IN_PROCESS_GPU,
                CefMode.DISABLE_GPU_COMPOSITING,
                CefMode.SINGLE_PROCESS,
            ),
        )

    def test_browser_process_gets_in_process_gpu(self) -> None:
        args = ["--lang=en_US", "--enable-logging"]
        self.assertEqual(
            wrapper_arguments(args, CefMode.IN_PROCESS_GPU),
            args + ["--in-process-gpu"],
        )

    def test_renderer_and_utility_processes_pass_through(self) -> None:
        for child in ("renderer", "utility", "gpu-process"):
            args = [f"--type={child}", "--lang=en_US"]
            self.assertEqual(wrapper_arguments(args, CefMode.SINGLE_PROCESS), args)

    def test_browser_process_gets_combined_in_process_software_mode(self) -> None:
        self.assertEqual(
            wrapper_arguments([], CefMode.IN_PROCESS_DISABLE_GPU),
            [
                "--in-process-gpu",
                "--disable-gpu",
                "--disable-gpu-compositing",
            ],
        )

    def test_combined_mode_pairs_main_steam_cef_switches(self) -> None:
        self.assertEqual(
            main_process_arguments(CefMode.IN_PROCESS_DISABLE_GPU),
            ["-cef-disable-gpu", "-cef-disable-gpu-compositing"],
        )
        self.assertEqual(main_process_arguments(CefMode.IN_PROCESS_GPU), [])

    def test_duplicate_flags_are_not_appended(self) -> None:
        args = ["--disable-gpu", "--disable-gpu-compositing"]
        self.assertEqual(
            wrapper_arguments(args, CefMode.DISABLE_GPU_COMPOSITING),
            args,
        )

    def test_single_process_mode_uses_approved_pair(self) -> None:
        self.assertEqual(
            wrapper_arguments([], CefMode.SINGLE_PROCESS),
            ["--disable-gpu", "--single-process"],
        )


if __name__ == "__main__":
    unittest.main()
