from __future__ import annotations

import enum
from typing import Iterable, List, Sequence, Set


class CefMode(str, enum.Enum):
    IN_PROCESS_DISABLE_GPU = "in-process-disable-gpu"
    IN_PROCESS_GPU = "in-process-gpu"
    DISABLE_GPU_COMPOSITING = "disable-gpu-compositing"
    SINGLE_PROCESS = "single-process"


MODE_ARGUMENTS = {
    CefMode.IN_PROCESS_GPU: ("--in-process-gpu",),
    CefMode.IN_PROCESS_DISABLE_GPU: (
        "--in-process-gpu",
        "--disable-gpu",
        "--disable-gpu-compositing",
    ),
    CefMode.DISABLE_GPU_COMPOSITING: (
        "--disable-gpu",
        "--disable-gpu-compositing",
    ),
    CefMode.SINGLE_PROCESS: ("--disable-gpu", "--single-process"),
}

MAIN_ARGUMENTS = {
    CefMode.IN_PROCESS_DISABLE_GPU: (
        "-cef-disable-gpu",
        "-cef-disable-gpu-compositing",
    ),
}


def _flag_name(argument: str) -> str:
    return argument.split("=", 1)[0]


def wrapper_arguments(
    arguments: Sequence[str],
    mode: CefMode,
) -> List[str]:
    """Return semantic argv for a Steam WebHelper invocation.

    Only the browser invocation receives compatibility switches. Renderer,
    utility, and GPU child processes are passed through unchanged.
    """

    result = list(arguments)
    if any(argument.startswith("--type=") for argument in result):
        return result
    present: Set[str] = {_flag_name(argument) for argument in result}
    for flag in MODE_ARGUMENTS[mode]:
        if flag not in present:
            result.append(flag)
            present.add(flag)
    return result


def main_process_arguments(mode: CefMode) -> List[str]:
    """Return Steam client switches paired with the WebHelper mode."""

    return list(MAIN_ARGUMENTS.get(mode, ()))
