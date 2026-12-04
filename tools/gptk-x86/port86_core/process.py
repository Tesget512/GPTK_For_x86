from __future__ import annotations

import dataclasses
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from typing import Callable, Dict, List, MutableMapping, Optional, Sequence, Tuple


@dataclasses.dataclass(frozen=True)
class CommandResult:
    argv: Tuple[str, ...]
    returncode: int
    output: str
    elapsed_s: float
    timed_out: bool = False


@dataclasses.dataclass(frozen=True)
class WineProcessResult:
    returncode: int
    timed_out: bool
    elapsed_s: float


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
    assert process.stdout is not None

    def _reader() -> None:
        try:
            for line in process.stdout:
                lines.append(line)
                if on_line is not None:
                    on_line(line.rstrip("\n"))
        finally:
            process.stdout.close()

    reader = threading.Thread(
        target=_reader,
        name="port86-command-output",
        daemon=True,
    )
    reader.start()
    try:
        process.wait(timeout=max(0.1, timeout - (time.monotonic() - started)))
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
    finally:
        reader.join(timeout=5)
    elapsed = round(time.monotonic() - started, 3)
    return CommandResult(
        argv=tuple(argv),
        returncode=124 if timed_out else int(process.returncode),
        output="".join(lines),
        elapsed_s=elapsed,
        timed_out=timed_out,
    )


def run_wine_with_file_stdio(
    argv: Sequence[str],
    *,
    env: Optional[MutableMapping[str, str]],
    cwd: Optional[str],
    log_path: Path,
    timeout: Optional[float],
    forward_output: bool = True,
) -> WineProcessResult:
    """Run Wine with regular-file stdio and optionally tail it to our stdout.

    Electron/Node applications under Wine may call uv_pipe_open on inherited
    stdout. Anonymous Unix pipes surface as unsupported Windows pipe handles
    and can fail with EBADF. The Wine process therefore sees a regular file,
    while the Port86 parent still receives incremental output through a
    tailing thread.
    """

    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    stop_event = threading.Event()
    started = time.monotonic()

    def _tail_worker() -> None:
        with log_path.open("rb") as reader:
            while True:
                chunk = reader.read(8192)
                if chunk:
                    if forward_output:
                        try:
                            sys.stdout.buffer.write(chunk)
                            sys.stdout.buffer.flush()
                        except (BrokenPipeError, OSError):
                            return
                    continue
                if stop_event.is_set():
                    return
                time.sleep(0.05)

    with log_path.open("wb") as sink:
        process = subprocess.Popen(
            list(argv),
            env=dict(env) if env is not None else None,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=sink,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        tailer = threading.Thread(
            target=_tail_worker,
            name="port86-wine-log-tail",
            daemon=True,
        )
        tailer.start()
        try:
            try:
                return WineProcessResult(
                    returncode=int(process.wait(timeout=timeout)),
                    timed_out=False,
                    elapsed_s=round(time.monotonic() - started, 3),
                )
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=5)
                return WineProcessResult(
                    returncode=124,
                    timed_out=True,
                    elapsed_s=round(time.monotonic() - started, 3),
                )
        finally:
            stop_event.set()
            tailer.join(timeout=2.0)


def spawn_detached_wine(
    argv: Sequence[str],
    *,
    env: Optional[MutableMapping[str, str]],
    cwd: Optional[str] = None,
) -> subprocess.Popen[bytes]:
    """Start a long-lived Win32 GUI tool without inherited shell handles."""

    return subprocess.Popen(
        list(argv),
        env=dict(env) if env is not None else None,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
