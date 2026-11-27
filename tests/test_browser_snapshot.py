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
        self.assertIn("[1]", text)
        self.assertIn("→", text)

    def test_format_with_aria_tree(self) -> None:
        text = format_interactive_snapshot(
            url="https://example.com",
            title="Example",
            elements=[],
            aria_tree="- button Submit",
        )
        self.assertIn("Accessibility tree:", text)
        self.assertIn("Submit", text)


if __name__ == "__main__":
    unittest.main()
