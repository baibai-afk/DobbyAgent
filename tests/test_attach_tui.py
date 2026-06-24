import unittest

from agent.ingest.commands import parse_slash_command


class TestAttachSlashCommands(unittest.TestCase):
    def test_attach_command(self) -> None:
        cmd = parse_slash_command("/attach report.pdf img.png")
        assert cmd is not None
        self.assertEqual(cmd.name, "attach")
        self.assertEqual(cmd.paths, ["report.pdf", "img.png"])
        self.assertFalse(cmd.parse)

    def test_attach_with_parse_flag(self) -> None:
        cmd = parse_slash_command("/attach --parse video.mp4")
        assert cmd is not None
        self.assertTrue(cmd.parse)
        self.assertEqual(cmd.paths, ["video.mp4"])

    def test_attachments_list(self) -> None:
        cmd = parse_slash_command("/attachments")
        assert cmd is not None
        self.assertEqual(cmd.name, "attachments")

    def test_non_slash_returns_none(self) -> None:
        self.assertIsNone(parse_slash_command("hello"))


if __name__ == "__main__":
    unittest.main()
