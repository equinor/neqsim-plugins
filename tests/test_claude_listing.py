"""Check the metadata Claude shows for the plugin without building or network access."""

import json
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/neqsim-session"
# Read only by Anthropic's directory and rejected as unknown in a marketplace entry.
DIRECTORY_ONLY = {
    "icon",
    "documentationUrl",
    "supportUrl",
    "privacyPolicyUrl",
    "termsOfServiceUrl",
}


class ClaudeListingTest(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(
            (PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
        )
        self.market = json.loads(
            (ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8")
        )

    def test_manifest_presentation(self):
        manifest = self.manifest
        self.assertEqual(manifest["displayName"], "NeqSim")
        self.assertTrue(manifest["author"]["name"])
        self.assertTrue(manifest["keywords"])
        for field in ("homepage", "documentationUrl", "supportUrl"):
            self.assertTrue(manifest[field].startswith("https://"), field)
        canonical = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        for field in ("name", "version", "description", "license"):
            self.assertEqual(manifest[field], canonical[field], field)

    def test_icon_is_a_square_png_inside_the_plugin(self):
        icon = self.manifest["icon"]
        self.assertTrue(icon.startswith("./assets/"))
        image = (PLUGIN / icon[2:]).read_bytes()
        self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack_from(">II", image, 16)
        self.assertEqual(width, height)
        self.assertGreaterEqual(width, 256)

    def test_marketplace_entry(self):
        self.assertTrue(self.market["description"])
        (entry,) = self.market["plugins"]
        self.assertEqual(entry["name"], self.manifest["name"])
        self.assertEqual(entry["displayName"], self.manifest["displayName"])
        self.assertTrue(entry["category"] and entry["tags"])
        self.assertFalse(DIRECTORY_ONLY & set(entry))
        # plugin.json wins on version, so the entry must not carry a second copy.
        self.assertNotIn("version", entry)


if __name__ == "__main__":
    unittest.main()
