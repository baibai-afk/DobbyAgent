import unittest

from agent.config import reset_settings
from agent.schedule.parser import (
    TEMPLATE_DEFAULT_CRON,
    cron_for_template,
    resolve_cron,
)
from agent.schedule.templates import resolve_prompt


class TestScheduleParser(unittest.TestCase):
    def setUp(self):
        reset_settings()

    def test_resolve_preset(self):
        self.assertEqual(resolve_cron("daily_9am"), "0 9 * * *")

    def test_resolve_five_field(self):
        self.assertEqual(resolve_cron("0 10 * * 1"), "0 10 * * 1")

    def test_invalid_cron(self):
        with self.assertRaises(ValueError):
            resolve_cron("invalid")

    def test_template_cron(self):
        self.assertEqual(cron_for_template("daily_report"), TEMPLATE_DEFAULT_CRON["daily_report"])

    def test_resolve_prompt_template(self):
        prompt = resolve_prompt("daily_report", None)
        self.assertIn("daily report", prompt.lower())

    def test_web_digest_template(self):
        prompt = resolve_prompt("web_digest", None)
        self.assertIn("web_search", prompt.lower())
        self.assertEqual(cron_for_template("web_digest"), "0 9 * * *")

    def test_resolve_prompt_required(self):
        with self.assertRaises(ValueError):
            resolve_prompt(None, None)


if __name__ == "__main__":
    unittest.main()
