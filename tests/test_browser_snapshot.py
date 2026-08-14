import unittest

from agent.browser.snapshot import format_interactive_snapshot


class TestBrowserSnapshot(unittest.TestCase):
    def test_format_interactive_snapshot(self) -> None:
        text = format_interactive_snapshot(
            url="https://example.com",
            title="Example",
            elements=[
                {
                    "role": "link",
                    "text": "More info",
                    "selector": "a[href='/info']",
                    "href": "https://example.com/info",
                    "tag": "a",
                },
                {
                    "role": "input",
                    "text": "Search",
                    "selector": "input[name='q']",
                    "href": "",
                    "tag": "input",
                },
            ],
        )
        self.assertIn("Example", text)
        self.assertIn("input[name='q']", text)
        self.assertIn("More info", text)


if __name__ == "__main__":
    unittest.main()
