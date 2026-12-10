import tempfile, unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import _home  # noqa: F401  isolates FACTORY_HOME; must precede factory imports
from factory import icons
from factory.roster import ROSTER


class IconsTest(unittest.TestCase):
    def test_deterministic_valid_and_distinct(self):
        a = icons.svg_avatar("Forge", "Web app builder")
        self.assertEqual(a, icons.svg_avatar("Forge", "Web app builder"))
        self.assertNotEqual(a, icons.svg_avatar("Bolt", "Web app builder"))
        ET.fromstring(a)  # well-formed XML
        svgs = {icons.svg_avatar(r["name"], r["role"], r["specialties"], r["emblem"]) for r in ROSTER}
        self.assertEqual(len(svgs), len(ROSTER))

    def test_roster_emblems_match_roles(self):
        for r in ROSTER:
            self.assertIn(r["emblem"], icons.EMBLEMS)
            self.assertEqual(icons.emblem_for(r["role"], r["specialties"]), r["emblem"], r["slug"])

    def test_emblem_for_short_keywords_need_whole_words(self):
        self.assertEqual(icons.emblem_for("QA lead"), "compass")  # "lead" beats... role order: compass first
        self.assertEqual(icons.emblem_for("Quality", ["qa"]), "shield")
        self.assertEqual(icons.emblem_for("Equalizer"), "spark")  # "qa" inside a word does not count
        self.assertEqual(icons.emblem_for("Orchestrator"), "compass")

    def test_provider_hook_and_fallback(self):
        calls = []

        def good(name, role, prompt, out):
            calls.append(prompt)
            Path(out).write_bytes(b"png")
            return True

        def broken(*a):
            raise RuntimeError("api down")

        with tempfile.TemporaryDirectory() as d, mock.patch.dict(icons.PROVIDERS, {"good": good, "broken": broken}):
            self.assertEqual(icons.generate_icon("Ada", "Researcher", d, provider="good").name, "icon.png")
            self.assertIn("Ada", calls[0])
            with mock.patch("builtins.print"):
                self.assertEqual(icons.generate_icon("Ada", "Researcher", d, provider="broken").name, "icon.svg")
            self.assertTrue((Path(d) / "icon.svg").exists())


if __name__ == "__main__":
    unittest.main()
