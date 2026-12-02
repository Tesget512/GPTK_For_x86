#!/usr/bin/env python3
"""Shared AMDGPU health sampling and crash-safe per-case evidence."""

from __future__ import annotations

import dataclasses
import datetime
import json
import os
import pathlib
import re
import subprocess
import tempfile
import time
from typing import Dict, List, Optional, Sequence, Tuple


IOREG = pathlib.Path("/usr/sbin/ioreg")
PS = pathlib.Path("/bin/ps")
SYS_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
WINE_MARKERS = (
    "wineloader",
    "wineserver",
    "wine64-preloader",
    "wine64",
    "winedevice.exe",
)


@dataclasses.dataclass(frozen=True)
class Health:
    recovery_count: int
    gpu_activity: int
    total_power: int
    in_use_vid_memory: int
    orphaned_vid_memory: int
    sampled_at: str
    last_submission_pids: Tuple[int, ...] = ()
    last_submission_processes: Tuple[str, ...] = ()

    def as_dict(self) -> Dict[str, object]:
        return {
            "recovery_count": self.recovery_count,
            "gpu_activity": self.gpu_activity,
            "total_power": self.total_power,
            "in_use_vid_memory": self.in_use_vid_memory,
            "orphaned_vid_memory": self.orphaned_vid_memory,
            "sampled_at": self.sampled_at,
            "last_submission_pids": list(self.last_submission_pids),
            "last_submission_processes": list(self.last_submission_processes),
        }


def _sampled_at() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def parse_health(text: str, sampled_at: Optional[str] = None) -> Health:
    wanted = {
        "recoveryCount",
        "GPU Activity(%)",
        "Total Power(W)",
        "inUseVidMemoryBytes",
        "orphanedReusableVidMemoryBytes",
    }
    values: Dict[str, List[int]] = {key: [] for key in wanted}
    for key, value in re.findall(r'"([^"]+)"\s*=\s*([0-9]+)', text):
        if key in values:
            values[key].append(int(value))
    missing = [key for key, found in values.items() if not found]
    if missing:
        raise RuntimeError("missing IOAccelerator values: " + ", ".join(sorted(missing)))

    submission_pids: List[int] = []
    for value in re.findall(r'"fLastSubmissionPID"\s*=\s*([0-9]+)', text):
        pid = int(value)
        if pid and pid not in submission_pids:
            submission_pids.append(pid)

    return Health(
        recovery_count=max(values["recoveryCount"]),
        gpu_activity=max(values["GPU Activity(%)"]),
        total_power=max(values["Total Power(W)"]),
        in_use_vid_memory=max(values["inUseVidMemoryBytes"]),
        orphaned_vid_memory=max(values["orphanedReusableVidMemoryBytes"]),
        sampled_at=sampled_at or _sampled_at(),
        last_submission_pids=tuple(submission_pids),
    )


def resolve_submission_processes(
    pids: Sequence[int], timeout_s: float = 1.0
) -> Tuple[str, ...]:
    unique_pids = tuple(dict.fromkeys(pid for pid in pids if pid > 0))
    if not unique_pids:
        return ()
    try:
        proc = subprocess.run(
            [str(PS), "ax", "-o", "pid=,comm="],
            env={"PATH": SYS_PATH},
            capture_output=True,
            text=True,
            timeout=max(0.1, timeout_s),
            check=False,
        )
    except Exception:
        return tuple("<unresolved>" for _ in unique_pids)

    names: Dict[int, str] = {}
    for line in proc.stdout.splitlines():
        fields = line.strip().split(maxsplit=1)
        if len(fields) != 2:
            continue
        try:
            names[int(fields[0])] = fields[1]
        except ValueError:
            continue
    if proc.returncode != 0:
        return tuple("<unresolved>" for _ in unique_pids)
    return tuple(names.get(pid, "<exited>") for pid in unique_pids)


def sample_health(timeout_s: float = 3.0) -> Health:
    started = time.monotonic()
    proc = subprocess.run(
        [str(IOREG), "-r", "-c", "IOAccelerator", "-k", "IOPCIMatch"],
        env={"PATH": SYS_PATH},
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=True,
    )
    health = parse_health(proc.stdout)
    remaining = max(0.1, timeout_s - (time.monotonic() - started))
    return dataclasses.replace(
        health,
        last_submission_processes=resolve_submission_processes(
            health.last_submission_pids, remaining
        ),
    )


def submission_class(health: Health, case_pid: Optional[int] = None) -> str:
    if not health.last_submission_pids:
        return "unknown"
    if case_pid is not None and case_pid in health.last_submission_pids:
        return "case"
    names = " ".join(health.last_submission_processes).lower()
    if any(marker in names for marker in WINE_MARKERS):
        return "wine"
    if not names or "<exited>" in names or "<unresolved>" in names:
        return "unknown"
    return "external"


def health_payload(
    health: Health, case_pid: Optional[int] = None
) -> Dict[str, object]:
    payload = health.as_dict()
    payload["submission_class"] = submission_class(health, case_pid)
    return payload


def process_failure(
    context: str,
    timed_out: bool,
    returncode: Optional[int],
    timeout_s: float,
) -> Optional[str]:
    if timed_out:
        return f"{context}: case deadline exceeded ({timeout_s:.3f}s)"
    if returncode is None:
        return f"{context}: child process has no exit code"
    if returncode != 0:
        return f"{context}: child process exited with rc={returncode}"
    return None


def write_json_atomic(path: pathlib.Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def _append_jsonl(path: pathlib.Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


class CaseEvidence:
    """Append-only health events plus an atomically updated case snapshot."""

    def __init__(
        self,
        case_id: str,
        command: Sequence[str],
        health_path: pathlib.Path,
        case_path: pathlib.Path,
    ) -> None:
        self.case_id = case_id
        self.command = list(command)
        self.health_path = health_path
        self.case_path = case_path
        self.case_pid: Optional[int] = None
        self.status = "RUNNING"
        self.error: Optional[str] = None
        self.rc: Optional[int] = None
        self.elapsed_s: Optional[float] = None
        self.baseline: Optional[Health] = None
        self.preflight_samples: List[Health] = []
        self.samples: List[Health] = []
        self.after: Optional[Health] = None
        self.settle_samples: List[Health] = []
        self.events: List[Dict[str, object]] = []
        self._terminal = False
        self._terminal_signature: Optional[Tuple[object, ...]] = None
        self.started_at = _sampled_at()
        self.health_path.parent.mkdir(parents=True, exist_ok=True)
        self.health_path.write_text("", encoding="utf-8")
        self._write_case()

    def _snapshot(self) -> Dict[str, object]:
        return {
            "case": self.case_id,
            "command": self.command,
            "status": self.status,
            "error": self.error,
            "rc": self.rc,
            "elapsed_s": self.elapsed_s,
            "started_at": self.started_at,
            "health_log": str(self.health_path),
            "case_evidence": str(self.case_path),
            "baseline": (
                health_payload(self.baseline, self.case_pid)
                if self.baseline
                else None
            ),
            "preflight_samples": [
                health_payload(sample, self.case_pid)
                for sample in self.preflight_samples
            ],
            "samples": [
                health_payload(sample, self.case_pid)
                for sample in self.samples
            ],
            "after": (
                health_payload(self.after, self.case_pid)
                if self.after
                else None
            ),
            "settle_samples": [
                health_payload(sample, self.case_pid)
                for sample in self.settle_samples
            ],
            "events": self.events,
        }

    def _write_case(self) -> None:
        write_json_atomic(self.case_path, self._snapshot())

    def set_run_meta(
        self,
        *,
        rc: Optional[int] = None,
        elapsed_s: Optional[float] = None,
    ) -> None:
        if rc is not None:
            self.rc = rc
        if elapsed_s is not None:
            self.elapsed_s = elapsed_s
        self._write_case()

    def record(self, event: str, health: Optional[Health] = None, **extra: object) -> None:
        payload: Dict[str, object] = {
            "event": event,
            "case": self.case_id,
            "case_pid": self.case_pid,
            "recorded_at": _sampled_at(),
        }
        if health is not None:
            payload.update(health_payload(health, self.case_pid))
        payload.update(extra)
        _append_jsonl(self.health_path, payload)
        self.events.append(payload)
        if event == "preflight" and health is not None:
            self.preflight_samples.append(health)
        elif event == "baseline" and health is not None:
            self.baseline = health
        elif event == "sample" and health is not None:
            self.samples.append(health)
        elif event == "after" and health is not None:
            self.after = health
        elif event == "settle" and health is not None:
            self.settle_samples.append(health)
        self._write_case()

    def finish(
        self,
        status: str,
        *,
        rc: Optional[int] = None,
        elapsed_s: Optional[float] = None,
        error: Optional[str] = None,
        output: str = "",
        text_log_path: Optional[pathlib.Path] = None,
    ) -> Dict[str, object]:
        self.status = status
        if rc is not None:
            self.rc = rc
        if elapsed_s is not None:
            self.elapsed_s = elapsed_s
        if error is not None:
            self.error = error
        signature = (self.status, self.rc, self.elapsed_s, self.error)
        if signature != self._terminal_signature:
            terminal_event = {
                "event": "finish_update" if self._terminal else "finish",
                "case": self.case_id,
                "recorded_at": _sampled_at(),
                "status": self.status,
                "rc": self.rc,
                "elapsed_s": self.elapsed_s,
                "error": self.error,
            }
            if output:
                terminal_event["output_tail"] = output[-8192:]
            _append_jsonl(self.health_path, terminal_event)
            self.events.append(terminal_event)
            self._terminal = True
            self._terminal_signature = signature
        self._write_case()
        if text_log_path is not None:
            lines = [
                f"CMD: {' '.join(self.command)}",
                f"STATUS: {status}",
                f"RC: {rc}",
                f"ELAPSED_S: {elapsed_s}",
                f"ERROR: {error or 'none'}",
                f"HEALTH_LOG: {self.health_path}",
                f"CASE_EVIDENCE: {self.case_path}",
                "",
            ]
            lines.extend(
                "EVENT=" + json.dumps(event, sort_keys=True)
                for event in self.events
            )
            if output:
                lines.extend(("", "PROCESS_OUTPUT:", output.rstrip()))
            text_log_path.parent.mkdir(parents=True, exist_ok=True)
            text_log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self._snapshot()

    def snapshot(self) -> Dict[str, object]:
        return self._snapshot()


def self_test() -> None:
    fixture = "\n".join(
        [
            '"recoveryCount"=0',
            '"GPU Activity(%)"=3',
            '"Total Power(W)"=20',
            '"inUseVidMemoryBytes"=100',
            '"orphanedReusableVidMemoryBytes"=0',
            '"fLastSubmissionPID"=5648',
            '"recoveryCount"=1',
            '"GPU Activity(%)"=7',
            '"Total Power(W)"=25',
            '"inUseVidMemoryBytes"=200',
            '"orphanedReusableVidMemoryBytes"=4',
            '"fLastSubmissionPID"=1234',
            '"fLastSubmissionPID"=5648',
        ]
    )
    health = parse_health(fixture, sampled_at="2026-12-02T20:00:00+08:00")
    assert health.recovery_count == 1
    assert health.gpu_activity == 7
    assert health.orphaned_vid_memory == 4
    assert health.last_submission_pids == (5648, 1234)
    assert health.as_dict()["sampled_at"] == "2026-12-02T20:00:00+08:00"

    resolved = resolve_submission_processes((os.getpid(), 99999999))
    assert resolved[0] != "<exited>"
    assert resolved[1] == "<exited>"
    assert submission_class(
        dataclasses.replace(
            health,
            last_submission_pids=(os.getpid(),),
            last_submission_processes=(resolved[0],),
        ),
        os.getpid(),
    ) == "case"
    assert submission_class(
        dataclasses.replace(
            health,
            last_submission_pids=(5648,),
            last_submission_processes=("Microsoft Edge Helper",),
        )
    ) == "external"
    assert submission_class(
        dataclasses.replace(
            health,
            last_submission_pids=(42,),
            last_submission_processes=("wineloader",),
        )
    ) == "wine"
    assert submission_class(
        dataclasses.replace(
            health,
            last_submission_pids=(42,),
            last_submission_processes=("<exited>",),
        )
    ) == "unknown"
    assert process_failure("fixture", True, 124, 1.5) == (
        "fixture: case deadline exceeded (1.500s)"
    )
    assert process_failure("fixture", False, 7, 1.5) == (
        "fixture: child process exited with rc=7"
    )
    assert process_failure("fixture", False, 0, 1.5) is None

    try:
        parse_health('"recoveryCount"=0')
    except RuntimeError:
        pass
    else:
        raise AssertionError("missing IOAccelerator fields were accepted")

    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        evidence = CaseEvidence(
            "fixture",
            ("probe", "arg"),
            root / "fixture.health.jsonl",
            root / "fixture.case.json",
        )
        baseline = dataclasses.replace(health, recovery_count=0)
        evidence.record("baseline", baseline)
        evidence.record("sample", dataclasses.replace(health, gpu_activity=74))
        evidence.record("error", error="simulated abort")
        snapshot = evidence.finish(
            "ABORT",
            rc=0,
            elapsed_s=1.25,
            error="simulated abort",
            text_log_path=root / "fixture.log",
        )
        assert snapshot["baseline"] is not None
        assert len(snapshot["samples"]) == 1
        assert snapshot["error"] == "simulated abort"
        assert snapshot["rc"] == 0
        assert snapshot["elapsed_s"] == 1.25
        assert len((root / "fixture.health.jsonl").read_text().splitlines()) == 4
        assert json.loads((root / "fixture.case.json").read_text())["status"] == "ABORT"
        assert "EVENT=" in (root / "fixture.log").read_text()
        updated = evidence.finish("ABORT", error="simulated abort")
        assert updated["rc"] == 0
        assert updated["elapsed_s"] == 1.25
        assert updated["error"] == "simulated abort"
        assert len((root / "fixture.health.jsonl").read_text().splitlines()) == 4
        enriched = evidence.finish("ABORT", error="simulated follow-up")
        assert enriched["error"] == "simulated follow-up"
        assert len((root / "fixture.health.jsonl").read_text().splitlines()) == 5
