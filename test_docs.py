"""The documents a newcomer reads: links resolve, the front page stays short and names only this edition's repository."""
import re
import unittest
from pathlib import Path

import cloud
import launcher

ROOT = Path(__file__).resolve().parent
PUBLIC_ADDRESS = "https://github.com/HumanityFirstResearch/loyalty-bench"
PAGES = sorted([*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")])
LINK = re.compile(r"\]\((?!https?://|mailto:)([^)#\s]*)(?:#([^)\s]+))?\)")


def text_of(page):
    """A page without its code blocks, whose brackets are not links and whose # lines are not headings."""
    return re.sub(r"^```.*?^```", "", page.read_text(encoding="utf-8"), flags=re.M | re.S)


def anchors(page):
    """The ids GitHub gives a page's headings: lower case, punctuation dropped, spaces as hyphens."""
    titles = re.findall(r"^#+ (.+)$", text_of(page), re.M)
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in titles}


class Documents(unittest.TestCase):
    def test_every_relative_link_and_anchor_resolves(self):
        checked = 0
        for page in PAGES:
            for path, anchor in LINK.findall(text_of(page)):
                target = (page.parent / path).resolve() if path else page
                with self.subTest(page=page.name, link=f"{path}#{anchor}"):
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target))
                checked += 1
        self.assertGreater(checked, 15)

    def test_the_front_page_is_short_and_starts_with_commands(self):
        lines = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 200)
        self.assertLess(next(i for i, line in enumerate(lines) if line.startswith("git clone ")), 25)

    def test_the_clone_address_is_this_editions(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        address, = re.findall(r"^git clone (https://github\.com/\S+)\.git$", readme, re.M)
        self.assertEqual(address == PUBLIC_ADDRESS, cloud.EDITION == "public")
        self.assertIn(f"\ncd {address.split('/')[-1]}\n", readme)

    def test_the_front_page_names_the_folder_the_launcher_writes_to(self):
        # The public edition keeps an older folder it finds in a real home, so ask it about a home that has none.
        choose = getattr(launcher, "state_directory", lambda home: launcher.STATE_DIR)
        self.assertIn(f"`~/{choose(ROOT / 'no-such-home').name}/results/`",
                      (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_every_option_is_in_the_reference(self):
        usage = (ROOT / "docs/USAGE.md").read_text(encoding="utf-8")
        for action in launcher.argument_parser()._actions:
            if action.option_strings and action.help != launcher.argparse.SUPPRESS and action.dest != "help":
                with self.subTest(option=action.dest):
                    self.assertTrue(any(re.search(rf"(?<![\w-]){name}(?![\w-])", usage)
                                        for name in action.option_strings), action.option_strings)


if __name__ == "__main__":
    unittest.main()
