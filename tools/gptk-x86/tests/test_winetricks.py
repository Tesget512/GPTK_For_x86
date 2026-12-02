from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.winetricks import (
    STANDARD_VERBS,
    WinetricksInstaller,
    select_verbs,
    winetricks_environment,
)


class WinetricksTests(unittest.TestCase):
    def test_environment_uses_persistent_shared_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache = pathlib.Path(td) / "WinetricksCache"
            env = winetricks_environment({"HOME": td}, cache, proxy_url="http://127.0.0.1:7890")
            self.assertEqual(env["XDG_CACHE_HOME"], str(cache.resolve()))
            self.assertEqual(env["W_CACHE"], str(cache.resolve()))
            self.assertEqual(env["WINETRICKS_CACHE"], str(cache.resolve()))
            self.assertEqual(env["http_proxy"], "http://127.0.0.1:7890")
            self.assertEqual(env["https_proxy"], "http://127.0.0.1:7890")
            self.assertTrue(cache.is_dir())

    def test_standard_verb_order_is_stable(self) -> None:
        self.assertEqual(
            STANDARD_VERBS,
            (
                "corefonts",
                "vcrun2022",
                "d3dcompiler_47",
                "d3dcompiler_43",
                "d3dx11_43",
                "faudio",
            ),
        )

    def test_select_verbs_skips_recorded_verbs(self) -> None:
        self.assertEqual(
            select_verbs(STANDARD_VERBS, ("corefonts", "vcrun2022")),
            (
                "d3dcompiler_47",
                "d3dcompiler_43",
                "d3dx11_43",
                "faudio",
            ),
        )
        self.assertEqual(
            select_verbs(STANDARD_VERBS, ("corefonts",), force=True),
            STANDARD_VERBS,
        )

    def test_installer_streams_progress_and_reports_new_verbs(self) -> None:
        commands = []

        def runner(argv, env, timeout):
            commands.append((argv, env, timeout))
            return 0, "ok"

        events = []
        installer = WinetricksInstaller(runner=runner, timeout=123)
        result = installer.install(
            winetricks=pathlib.Path("/tmp/winetricks"),
            env={"PATH": "/usr/bin"},
            verbs=("corefonts", "faudio"),
            already_applied=(),
            on_progress=lambda index, total, verb: events.append((index, total, verb)),
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.installed, ("corefonts", "faudio"))
        self.assertEqual(events, [(1, 2, "corefonts"), (2, 2, "faudio")])
        self.assertEqual(
            [command[0] for command in commands],
            [
                ["/tmp/winetricks", "-q", "corefonts"],
                ["/tmp/winetricks", "-q", "faudio"],
            ],
        )
        self.assertTrue(all(command[2] == 123 for command in commands))


if __name__ == "__main__":
    unittest.main()
