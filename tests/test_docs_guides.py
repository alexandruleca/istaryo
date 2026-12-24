"""The how-to guides open the docs, and someone who never opens a terminal can follow each one."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDES = sorted((ROOT / "docs/guides").glob("*.md"))
SHOT = re.compile(r"!\[([^\]]+)\]\(((?:\.\./){2}site/src/assets/shots/[a-z-]+\.png)\)")


class GuideTests(unittest.TestCase):
    def test_the_sidebar_opens_with_every_guide(self):
        config = (ROOT / "site/astro.config.mjs").read_text(encoding="utf-8")
        sidebar = config[config.index("sidebar: ["):]
        self.assertLess(sidebar.index("label: 'Guides'"), sidebar.index("label: 'Reference'"))
        self.assertEqual(re.search(r"label: '([^']+)'", sidebar)[1], "Guides")
        guides = sidebar[:sidebar.index("label: 'Reference'")]
        self.assertEqual(sorted(re.findall(r"slug: 'guides/([^']+)'", guides)), [page.stem for page in GUIDES])
        self.assertTrue(10 <= len(GUIDES) <= 12, "Guides are a short list; more belongs in the reference")

    def test_a_guide_shows_its_screen_and_needs_no_terminal(self):
        for page in GUIDES:
            with self.subTest(page=page.name):
                text = page.read_text(encoding="utf-8")
                self.assertNotIn("`", text, "a guide names buttons, never a command or a setting's key")
                shots = SHOT.findall(text)
                self.assertEqual((len(shots), text.count("![")), (1, 1), "one shot from the screenshot script")
                alt, path = shots[0]
                self.assertGreater(len(alt), 20, "describe what the shot shows")
                self.assertTrue((page.parent / path).is_file(), f"{path} does not exist")
                self.assertRegex(text, r"(?m)^1\. ")
                self.assertIn("## If it does not work", text)
                self.assertRegex(text[text.index("## More"):], r"\]\(\.\./[a-z/-]+\.md", "link the reference page")

    def test_the_docs_index_lists_every_guide(self):
        index = (ROOT / "docs/README.md").read_text(encoding="utf-8")
        for page in GUIDES:
            with self.subTest(page=page.name):
                self.assertIn(f"](guides/{page.name})", index)


if __name__ == "__main__":
    unittest.main()
