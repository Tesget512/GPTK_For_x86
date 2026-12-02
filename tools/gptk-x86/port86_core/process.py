from __future__ import annotations

import dataclasses
import os
import signal
import subprocess
import time
from typing import Callable, Dict, List, MutableMapping, Optional, Sequence, Tuple


@dataclasses.dataclass(frozen=True)
class CommandResult:
    argv: Tuple[str, ...]
    returncode: int
    output: str
    elapsed_s: float
    timed_out: bool = False


def run_command(
    argv: Sequence[str],
    env: Optional[MutableMapping[str, str]] = None,
    timeout: float = 600.0,
    *,
    on_line: Optional[Callable[[str], None]] = None,
) -> CommandResult:
    started = time.monotonic()
    process = subprocess.Popen(
        list(argv),
        env=dict(env) if env is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    lines: List[str] = []
    timed_out = False
    try:
        assert process.stdout is not None
        for line in process.stdout:
            lines.append(line)
            if on_line is not None:
                on_line(line.rstrip("\n"))
        process.wait(timeout=max(0.1, timeout - (time.monotonic() - started)))
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
    elapsed = round(time.monotonic() - started, 3)
    return CommandResult(
        argv=tuple(argv),
        returncode=124 if timed_out else int(process.returncode),
        output="".join(lines),
        elapsed_s=elapsed,
        timed_out=timed_out,
    )
