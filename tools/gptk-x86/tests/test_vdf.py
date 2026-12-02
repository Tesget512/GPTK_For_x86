from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.vdf import VDFError, parse_vdf


class VDFTests(unittest.TestCase):
    def test_parses_paths_with_spaces_and_escapes(self) -> None:
        text = r'''
        "libraryfolders"
        {
            "0"
            {
                "path" "/Volumes/GM7 1TB/SteamLibrary"
                "apps" { "1249200" "1" }
            }
        }
        '''
        parsed = parse_vdf(text)
        self.assertEqual(
            parsed["libraryfolders"]["0"]["path"],
            "/Volumes/GM7 1TB/SteamLibrary",
        )
        self.assertEqual(parsed["libraryfolders"]["0"]["apps"]["1249200"], "1")

    def test_ignores_comments(self) -> None:
        parsed = parse_vdf('// heading\n"root" { "key" "value" }')
        self.assertEqual(parsed, {"root": {"key": "value"}})

    def test_rejects_unbalanced_braces(self) -> None:
        with self.assertRaises(VDFError):
            parse_vdf('"root" { "key" "value"')

    def test_rejects_trailing_tokens(self) -> None:
        with self.assertRaises(VDFError):
            parse_vdf('"root" { } "extra" "value"')


if __name__ == "__main__":
    unittest.main()
