from __future__ import annotations

import pathlib
import sys
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.prefix import (
    CancelledError,
    PrefixPipeline,
    PrefixStep,
)


class FakeBackend:
    def __init__(self) -> None:
        self.calls = []

    def wineboot(self) -> None:
        self.calls.append(PrefixStep.WINEBOOT)

    def probe_wow64(self) -> None:
        self.calls.append(PrefixStep.WOW64_PROBE)

    def set_win10(self) -> None:
        self.calls.append(PrefixStep.WIN10)

    def install_fonts(self) -> None:
        self.calls.append(PrefixStep.FONTS)

    def install_winetricks(self) -> None:
        self.calls.append(PrefixStep.WINETRICKS)

    def ensure_vc_runtime(self) -> None:
        self.calls.append(PrefixStep.VC_RUNTIME)


class PrefixPipelineTests(unittest.TestCase):
    def test_pipeline_runs_exact_required_order(self) -> None:
        backend = FakeBackend()
        events = []
        result = PrefixPipeline().initialize(
            backend,
            on_progress=lambda index, total, step: events.append((index, total, step)),
        )
        self.assertTrue(result.ok)
        self.assertEqual(backend.calls, list(PrefixStep))
        self.assertEqual(events[0], (1, 6, PrefixStep.WINEBOOT))
        self.assertEqual(events[-1], (6, 6, PrefixStep.VC_RUNTIME))

    def test_pipeline_cancels_between_steps(self) -> None:
        backend = FakeBackend()
        cancel = threading.Event()

        def progress(index, total, step):
            if index == 2:
                cancel.set()

        with self.assertRaises(CancelledError):
            PrefixPipeline().initialize(backend, cancel_event=cancel, on_progress=progress)
        self.assertEqual(
            backend.calls,
            [PrefixStep.WINEBOOT, PrefixStep.WOW64_PROBE],
        )

    def test_pipeline_requires_six_steps(self) -> None:
        self.assertEqual(len(tuple(PrefixStep)), 6)

    def test_fonts_run_after_winetricks_corefonts(self) -> None:
        self.assertEqual(
            tuple(PrefixStep),
            (
                PrefixStep.WINEBOOT,
                PrefixStep.WOW64_PROBE,
                PrefixStep.WIN10,
                PrefixStep.WINETRICKS,
                PrefixStep.FONTS,
                PrefixStep.VC_RUNTIME,
            ),
        )


if __name__ == "__main__":
    unittest.main()
