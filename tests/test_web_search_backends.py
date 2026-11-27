import time
import unittest
from unittest.mock import patch

from agent.web.search import _search_parallel, search_web


class TestWebSearchBackends(unittest.TestCase):
    def test_parallel_returns_first_successful_backend(self) -> None:
        def fake_search(query: str, *, backend: str, max_results: int, timeout: int, region: str):
            if backend == "bing":
                time.sleep(0.3)
                return [{"title": "Slow", "href": "https://slow.example", "body": "slow"}]
            if backend == "duckduckgo":
                time.sleep(0.05)
                return [{"title": "Fast", "href": "https://fast.example", "body": "fast"}]
            time.sleep(0.3)
            return []

        started = time.monotonic()
        with patch("agent.web.search._search_with_backend", side_effect=fake_search):
            results, errors = _search_parallel(
                "三角洲行动",
                backends=["bing", "duckduckgo", "google"],
                max_results=3,
                timeout=5.0,
                region="wt-wt",
            )
        elapsed = time.monotonic() - started

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Fast")
        self.assertLess(elapsed, 0.8)

    def test_search_web_raises_when_all_backends_fail(self) -> None:
        with patch(
            "agent.web.search._search_parallel",
            return_value=([], ["duckduckgo: timeout", "bing: timeout"]),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                search_web(
                    "test",
                    max_results=3,
                    backends="duckduckgo,bing",
                    timeout=5,
                    retries=0,
                    region="wt-wt",
                )
        self.assertIn("failed", str(ctx.exception).lower())

    def test_legacy_duckduckgo_passes_region(self) -> None:
        import sys
        from unittest.mock import MagicMock

        mock_ddgs = MagicMock()
        mock_ddgs.text.return_value = [{"title": "T", "href": "https://x", "body": "b"}]
        mock_ddgs_cls = MagicMock(return_value=MagicMock(__enter__=MagicMock(return_value=mock_ddgs), __exit__=MagicMock(return_value=False)))
        fake_module = MagicMock(DDGS=mock_ddgs_cls)

        with patch.dict(sys.modules, {"duckduckgo_search": fake_module}):
            from agent.web.search import _legacy_duckduckgo_search

            _legacy_duckduckgo_search(
                "test",
                max_results=3,
                timeout=5,
                backend="duckduckgo",
                region="cn-zh",
            )
        mock_ddgs.text.assert_called_once_with(
            "test", max_results=3, backend="duckduckgo", region="cn-zh"
        )


if __name__ == "__main__":
    unittest.main()
