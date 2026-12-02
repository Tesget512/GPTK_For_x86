from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.prefix_registry import dll_override_registry_lines, parse_dll_overrides


class PrefixRegistryTests(unittest.TestCase):
    def test_parses_and_normalizes_dll_override_specs(self) -> None:
        self.assertEqual(
            parse_dll_overrides(
                ["d3dcompiler_47=n,b", "winmm=native,builtin"]
            ),
            {
                "d3dcompiler_47": "n,b",
                "winmm": "native,builtin",
            },
        )

    def test_rejects_invalid_dll_override_mode(self) -> None:
        with self.assertRaises(ValueError):
            parse_dll_overrides(["winmm=magic"])

    def test_registry_lines_manage_only_named_values(self) -> None:
        text = "\n".join(
            dll_override_registry_lines(
                overrides={"winmm": "native,builtin"},
                delete_names=["d3dcompiler_47"],
            )
        )
        self.assertIn(
            r"[HKEY_CURRENT_USER\Software\Wine\DllOverrides]",
            text,
        )
        self.assertIn('"winmm"="native,builtin"', text)
        self.assertIn('"d3dcompiler_47"=-', text)


if __name__ == "__main__":
    unittest.main()
