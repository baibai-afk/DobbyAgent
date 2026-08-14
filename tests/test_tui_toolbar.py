import unittest

from agent.cli.tui.screens import parse_attach_paths


class TestTuiToolbar(unittest.TestCase):
    def test_parse_attach_paths(self) -> None:
        paths = parse_attach_paths(' "a.pdf" b.png  c.docx ')
        self.assertEqual(paths, ["a.pdf", "b.png", "c.docx"])

    def test_parse_multiline_paths(self) -> None:
        paths = parse_attach_paths("a.pdf\nb.png")
        self.assertEqual(paths, ["a.pdf", "b.png"])


if __name__ == "__main__":
    unittest.main()
