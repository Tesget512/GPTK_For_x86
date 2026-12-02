from __future__ import annotations

import dataclasses
import enum
import threading
from typing import Callable, Optional, Protocol


class PrefixStep(str, enum.Enum):
    WINEBOOT = "wineboot"
    WOW64_PROBE = "wow64_probe"
    WIN10 = "win10"
    FONTS = "fonts"
    WINETRICKS = "winetricks"
    VC_RUNTIME = "vc_runtime"


class CancelledError(RuntimeError):
    """Raised when the user cancels an in-flight container setup."""


class PrefixInitBackend(Protocol):
    def wineboot(self) -> None: ...

    def probe_wow64(self) -> None: ...

    def set_win10(self) -> None: ...

    def install_fonts(self) -> None: ...

    def install_winetricks(self) -> None: ...

    def ensure_vc_runtime(self) -> None: ...


@dataclasses.dataclass(frozen=True)
class PrefixInitResult:
    ok: bool
    completed_steps: tuple[PrefixStep, ...]


ProgressCallback = Callable[[int, int, PrefixStep], None]
StepCallback = Callable[[PrefixStep], None]


class PrefixPipeline:
    def steps(self) -> tuple[PrefixStep, ...]:
        return tuple(PrefixStep)

    def initialize(
        self,
        backend: PrefixInitBackend,
        *,
        cancel_event: Optional[threading.Event] = None,
        on_progress: Optional[ProgressCallback] = None,
        on_step: Optional[StepCallback] = None,
    ) -> PrefixInitResult:
        steps = self.steps()
        completed = []
        callbacks = {
            PrefixStep.WINEBOOT: backend.wineboot,
            PrefixStep.WOW64_PROBE: backend.probe_wow64,
            PrefixStep.WIN10: backend.set_win10,
            PrefixStep.FONTS: backend.install_fonts,
            PrefixStep.WINETRICKS: backend.install_winetricks,
            PrefixStep.VC_RUNTIME: backend.ensure_vc_runtime,
        }
        for index, step in enumerate(steps, start=1):
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("container initialization cancelled")
            if on_progress is not None:
                on_progress(index, len(steps), step)
            callbacks[step]()
            completed.append(step)
            if on_step is not None:
                on_step(step)
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("container initialization cancelled")
        return PrefixInitResult(ok=True, completed_steps=tuple(completed))
