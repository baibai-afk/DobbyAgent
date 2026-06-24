import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.approval import DANGEROUS_TOOLS, requires_approval
from agent.config import reset_settings
from agent.tools.spreadsheet_tools import WriteSpreadsheetTool


class TestSpreadsheetTools(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_write_csv(self) -> None:
        rows = [{"name": "Alice", "score": 10}, {"name": "Bob", "score": 20}]
        with patch("agent.tools.file.get_settings") as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            result = WriteSpreadsheetTool().run(path="out.csv", rows=rows)
        self.assertTrue(result.success)
        csv_path = self.root / "out.csv"
        self.assertTrue(csv_path.exists())
        with csv_path.open(encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            data = list(reader)
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["name"], "Alice")

    def test_write_xlsx_when_openpyxl_available(self) -> None:
        try:
            import openpyxl  # noqa: F401
        except ImportError:
            self.skipTest("openpyxl not installed")

        rows = [{"col": "value"}]
        with patch("agent.tools.file.get_settings") as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            result = WriteSpreadsheetTool().run(path="out.xlsx", rows=rows)
        self.assertTrue(result.success)
        self.assertTrue((self.root / "out.xlsx").exists())

    def test_requires_approval(self) -> None:
        self.assertIn("write_spreadsheet", DANGEROUS_TOOLS)
        self.assertTrue(requires_approval("write_spreadsheet", require_approval=True))


if __name__ == "__main__":
    unittest.main()
