"""Published docs show example home folders, never someone's own (docs/adr/README.md, "Names and paths")."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Names a reader takes for an example, and the user GitHub's runners sign in with.
EXAMPLES = {"user", "you", "me", "u", "alex", "alice", "test", "runner"}
HOME = re.compile(r"(?:(?<![\w.])/(?:home|Users)/|\\home\\|\b[A-Za-z]:[\\/]Users[\\/])([\w.$%-]+)(?=[\\/\s`'\",;:)]|$)")


def home_folders(text):
    """The user names of the home folders `text` names, examples left out."""
    return [name for name in HOME.findall(text) if name.lower() not in EXAMPLES]


class PrivatePathTests(unittest.TestCase):
    def test_docs_name_no_home_folder_of_a_real_person(self):
        for page in sorted((ROOT / "docs").rglob("*.md")):
            for number, line in enumerate(page.read_text(encoding="utf-8").splitlines(), 1):
                with self.subTest(page=str(page.relative_to(ROOT)), line=number):
                    self.assertEqual(home_folders(line), [], "write /home/user or C:\\Users\\user instead")

    def test_every_spelling_of_a_home_folder_is_found(self):
        for path in ("/home/jordan/code", "`/home/jordan`", "/Users/jordan/code", r"C:\Users\jordan\Desktop",
                     "c:/Users/jordan/Desktop", r"\\wsl.localhost\Ubuntu\home\jordan\code"):
            with self.subTest(path=path):
                self.assertEqual(home_folders(f"It ran in {path} and stopped."), ["jordan"])

    def test_examples_and_placeholders_pass(self):
        for path in ("/home/user/code", "/home/you", "/Users/<user>/code", r"C:\Users\<user>\code", "/home/…/code",
                     "app/home/summary.ts", "https://example.test/home/page"):
            with self.subTest(path=path):
                self.assertEqual(home_folders(path), [])


if __name__ == "__main__":
    unittest.main()
