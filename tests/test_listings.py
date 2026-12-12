"""Check the listing metadata each client shows, without building or network access."""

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


class PortableListingTest(unittest.TestCase):
    """Copilot CLI, VS Code, Codex and ChatGPT read the root Agent Plugins manifest."""

    def setUp(self):
        self.manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        self.claude = json.loads(
            (PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
        )

    def test_shared_fields_match_the_claude_manifest(self):
        self.assertIn("agent-plugins.org/schemas/1.", self.manifest["$schema"])
        for field in ("author", "homepage", "repository", "keywords"):
            self.assertEqual(self.manifest[field], self.claude[field], field)
        # Agent Plugins 1.0 reports unknown top-level fields, so keep to its set.
        allowed = {
            "$schema",
            "name",
            "version",
            "description",
            "author",
            "homepage",
            "repository",
            "license",
            "keywords",
            "extensions",
        }
        self.assertFalse(set(self.manifest) - allowed)

    def test_openai_interface(self):
        listing = self.manifest["extensions"]["com.openai"]["interface"]
        self.assertEqual(listing["displayName"], self.claude["displayName"])
        self.assertRegex(listing["brandColor"], r"^#[0-9A-Fa-f]{6}$")
        self.assertEqual(listing["websiteURL"], self.manifest["homepage"])
        for field in ("logo", "composerIcon"):
            self.assertTrue((PLUGIN / listing[field][2:]).is_file(), field)
        self.assertTrue(1 <= len(listing["defaultPrompt"]) <= 3)

    def test_copilot_marketplace_entry(self):
        market = json.loads(
            (ROOT / ".github/plugin/marketplace.json").read_text(encoding="utf-8")
        )
        self.assertTrue(market["metadata"]["description"])
        (entry,) = market["plugins"]
        self.assertEqual(entry["name"], self.manifest["name"])
        self.assertEqual(entry["version"], self.manifest["version"])
        for field in ("author", "homepage", "repository", "license", "keywords"):
            self.assertEqual(entry[field], self.manifest[field], field)
        self.assertTrue(entry["category"] and entry["tags"])

    def test_codex_marketplace_entry(self):
        market = json.loads(
            (ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8")
        )
        self.assertEqual(market["interface"]["displayName"], "NeqSim")
        (entry,) = market["plugins"]
        self.assertEqual(entry["name"], self.manifest["name"])
        self.assertTrue((ROOT / entry["source"]["path"] / "plugin.json").is_file())
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
        self.assertTrue(entry["category"])

    def test_readme_shows_the_logo_and_every_client(self):
        readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
        self.assertIn("./assets/neqsim-logo.png", readme)
        for client in ("Claude", "Copilot CLI", "VS Code", "Codex", "ChatGPT"):
            self.assertIn(client, readme)


if __name__ == "__main__":
    unittest.main()
