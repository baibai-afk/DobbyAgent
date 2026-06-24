import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.security.url_guard import UrlGuardError, validate_http_url


class TestHttpGuard(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.security.url_guard.get_settings")
    def test_allows_public_https(self, mock_settings) -> None:
        settings = mock_settings.return_value
        settings.http_block_private_hosts = True
        settings.http_allowed_hosts = ""
        with patch("agent.security.url_guard.socket.getaddrinfo") as mock_dns:
            mock_dns.return_value = [(2, 1, 6, "", ("93.184.216.34", 0))]
            url = validate_http_url("https://example.com/path")
        self.assertEqual(url, "https://example.com/path")

    @patch("agent.security.url_guard.get_settings")
    def test_blocks_loopback(self, mock_settings) -> None:
        settings = mock_settings.return_value
        settings.http_block_private_hosts = True
        settings.http_allowed_hosts = ""
        with self.assertRaises(UrlGuardError):
            validate_http_url("http://127.0.0.1/admin")

    @patch("agent.security.url_guard.get_settings")
    def test_blocks_metadata_ip(self, mock_settings) -> None:
        settings = mock_settings.return_value
        settings.http_block_private_hosts = True
        settings.http_allowed_hosts = ""
        with self.assertRaises(UrlGuardError):
            validate_http_url("http://169.254.169.254/latest/meta-data")

    @patch("agent.security.url_guard.get_settings")
    def test_blocks_private_rfc1918(self, mock_settings) -> None:
        settings = mock_settings.return_value
        settings.http_block_private_hosts = True
        settings.http_allowed_hosts = ""
        with self.assertRaises(UrlGuardError):
            validate_http_url("http://10.0.0.1/")

    def test_blocks_file_scheme(self) -> None:
        with self.assertRaises(UrlGuardError):
            validate_http_url("file:///etc/passwd")

    @patch("agent.security.url_guard.get_settings")
    def test_whitelist_allows_host(self, mock_settings) -> None:
        settings = mock_settings.return_value
        settings.http_block_private_hosts = True
        settings.http_allowed_hosts = "api.example.com,*.trusted.com"
        with patch("agent.security.url_guard.socket.getaddrinfo") as mock_dns:
            mock_dns.return_value = [(2, 1, 6, "", ("93.184.216.34", 0))]
            validate_http_url("https://api.example.com/v1")
            validate_http_url("https://hooks.trusted.com/x")

    @patch("agent.security.url_guard.get_settings")
    def test_whitelist_rejects_other_hosts(self, mock_settings) -> None:
        settings = mock_settings.return_value
        settings.http_block_private_hosts = False
        settings.http_allowed_hosts = "api.example.com"
        with self.assertRaises(UrlGuardError):
            validate_http_url("https://evil.com/")


if __name__ == "__main__":
    unittest.main()
