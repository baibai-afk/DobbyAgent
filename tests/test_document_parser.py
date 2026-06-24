import tempfile
import unittest
from pathlib import Path

from agent.ingest.parsers import parse_document


class TestDocumentParser(unittest.TestCase):
    def test_parse_markdown_and_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "readme.md"
            md.write_text("# Title\n\nBody text here.", encoding="utf-8")
            result = parse_document(md)
            self.assertEqual(result.format, "md")
            self.assertIn("Body text", result.text)

            html = Path(tmp) / "page.html"
            html.write_text("<html><body><p>Hello HTML</p></body></html>", encoding="utf-8")
            html_result = parse_document(html)
            self.assertEqual(html_result.format, "html")
            self.assertTrue(html_result.text)

    def test_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "long.txt"
            path.write_text("word " * 5000, encoding="utf-8")
            result = parse_document(path, max_chars=100)
            self.assertTrue(result.truncated)
            self.assertIn("truncated", result.text)


if __name__ == "__main__":
    unittest.main()
