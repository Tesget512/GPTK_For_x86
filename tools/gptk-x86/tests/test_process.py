import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from port86_core.process import (
    run_command,
    run_wine_with_file_stdio,
    spawn_detached_wine,
)


class FileBackedWineProcessTests(unittest.TestCase):
    def test_captures_stdout_and_stderr_in_regular_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "logs" / "run.log"
            result = run_wine_with_file_stdio(
                ["/bin/sh", "-c", "printf 'stdout-line\\n'; printf 'stderr-line\\n' >&2"],
                env=os.environ.copy(),
                cwd=None,
                log_path=log_path,
                timeout=5,
                forward_output=False,
            )

            self.assertEqual(result.returncode, 0)
            self.assertFalse(result.timed_out)
            self.assertTrue(log_path.is_file())
            self.assertTrue(stat.S_ISREG(log_path.stat().st_mode))
            text = log_path.read_text(encoding="utf-8")
            self.assertIn("stdout-line", text)
            self.assertIn("stderr-line", text)

    def test_returns_124_and_kills_process_group_on_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "run.log"
            started = time.monotonic()
            result = run_wine_with_file_stdio(
                ["/bin/sh", "-c", "sleep 10"],
                env=os.environ.copy(),
                cwd=None,
                log_path=log_path,
                timeout=0.2,
                forward_output=False,
            )
            elapsed = time.monotonic() - started

            self.assertEqual(result.returncode, 124)
            self.assertTrue(result.timed_out)
            self.assertLess(elapsed, 3.0)

    def test_preserves_environment_and_working_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_path = root / "run.log"
            env = os.environ.copy()
            env["PORT86_PROCESS_TEST"] = "expected-value"
            result = run_wine_with_file_stdio(
                [
                    "/bin/sh",
                    "-c",
                    "printf '%s|%s' \"$PORT86_PROCESS_TEST\" \"$PWD\"",
                ],
                env=env,
                cwd=str(root),
                log_path=log_path,
                timeout=5,
                forward_output=False,
            )

            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                log_path.read_text(encoding="utf-8"),
                f"expected-value|{root.resolve()}",
            )

    def test_natural_exit_124_is_not_reported_as_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_wine_with_file_stdio(
                ["/bin/sh", "-c", "exit 124"],
                env=os.environ.copy(),
                cwd=None,
                log_path=Path(tmp) / "run.log",
                timeout=5,
                forward_output=False,
            )
            self.assertEqual(result.returncode, 124)
            self.assertFalse(result.timed_out)

    def test_child_stdin_is_null_and_outputs_are_regular_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_wine_with_file_stdio(
                [
                    "/bin/sh",
                    "-c",
                    "test ! -t 0 && test -f /dev/fd/1 && test -f /dev/fd/2",
                ],
                env=os.environ.copy(),
                cwd=None,
                log_path=Path(tmp) / "run.log",
                timeout=5,
                forward_output=False,
            )
            self.assertEqual(result.returncode, 0)

    def test_timeout_kills_forked_child_in_process_group(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pid_file = root / "child.pid"
            env = os.environ.copy()
            env["PORT86_CHILD_PID_FILE"] = str(pid_file)
            result = run_wine_with_file_stdio(
                [
                    "/bin/sh",
                    "-c",
                    "sleep 30 & child=$!; printf '%s' \"$child\" > \"$PORT86_CHILD_PID_FILE\"; wait",
                ],
                env=env,
                cwd=None,
                log_path=root / "run.log",
                timeout=0.3,
                forward_output=False,
            )
            self.assertTrue(result.timed_out)
            child_pid = int(pid_file.read_text(encoding="utf-8"))
            time.sleep(0.1)
            with self.assertRaises(ProcessLookupError):
                os.kill(child_pid, 0)

    def test_run_command_uses_file_backed_stdio_for_wine_children(self) -> None:
        source = (
            Path(__file__).resolve().parents[1] / "gptk-x86"
        ).read_text(encoding="utf-8")
        cmd_run_source = source.split("def cmd_run(", 1)[1].split(
            "def _try_lock_cache_dir(",
            1,
        )[0]

        self.assertIn("from port86_core.process import run_wine_with_file_stdio", source)
        self.assertIn("run_wine_with_file_stdio(", cmd_run_source)
        self.assertNotIn("subprocess.run(cmd, env=env", cmd_run_source)

    def test_detached_wine_spawn_discards_inherited_stdio(self) -> None:
        process = spawn_detached_wine(
            ["/bin/sh", "-c", "printf should-not-be-inherited"],
            env=os.environ.copy(),
        )
        self.assertIsNone(process.stdin)
        self.assertIsNone(process.stdout)
        self.assertIsNone(process.stderr)
        self.assertEqual(process.wait(timeout=5), 0)

    def test_prefix_gui_tools_use_detached_spawn(self) -> None:
        source = (
            Path(__file__).resolve().parents[1] / "gptk-x86"
        ).read_text(encoding="utf-8")
        prefix_source = source.split("def cmd_prefix(", 1)[1].split(
            "def cmd_steam(",
            1,
        )[0]

        self.assertIn("spawn_detached_wine(", prefix_source)
        self.assertNotIn("subprocess.Popen([str(runner), action]", prefix_source)

    def test_prefix_init_scopes_winetricks_progress_to_pipeline_stage(self) -> None:
        source = (
            Path(__file__).resolve().parents[1] / "gptk-x86"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "progress_emitter=lambda _idx, _total, msg: _emit_progress(4, 6, msg)",
            source,
        )

    def test_crossover_run_logs_stay_outside_protected_bottle(self) -> None:
        source = (
            Path(__file__).resolve().parents[1] / "gptk-x86"
        ).read_text(encoding="utf-8")
        self.assertIn(
            'run_log_dir = PORT86_SUPPORT_DIR / "Logs"',
            source,
        )

    def test_tailer_survives_closed_parent_pipe(self) -> None:
        class BrokenBuffer:
            def write(self, _chunk):
                raise BrokenPipeError()

            def flush(self) -> None:
                raise BrokenPipeError()

        class BrokenStdout:
            buffer = BrokenBuffer()

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("port86_core.process.sys.stdout", BrokenStdout()):
                result = run_wine_with_file_stdio(
                    ["/bin/sh", "-c", "printf 'still-running\\n'"],
                    env=os.environ.copy(),
                    cwd=None,
                    log_path=Path(tmp) / "run.log",
                    timeout=5,
                    forward_output=True,
                )
            self.assertEqual(result.returncode, 0)

    def test_run_help_exposes_interactive_terminal_mode(self) -> None:
        cli = Path(__file__).resolve().parents[1] / "gptk-x86"
        result = subprocess.run(
            [sys.executable, "-B", str(cli), "run", "--help"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("--interactive", result.stdout)

    def test_generic_command_timeout_applies_while_output_is_open(self) -> None:
        started = time.monotonic()
        result = run_command(
            ["/bin/sh", "-c", "printf 'started\\n'; sleep 2; printf 'done\\n'"],
            env=os.environ.copy(),
            timeout=0.2,
        )
        elapsed = time.monotonic() - started

        self.assertTrue(result.timed_out)
        self.assertEqual(result.returncode, 124)
        self.assertLess(elapsed, 1.5)


if __name__ == "__main__":
    unittest.main()
