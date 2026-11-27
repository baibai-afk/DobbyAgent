import unittest

from agent.llm import _friendly_llm_error, _is_transient_network_error


class FriendlyLlmErrorTests(unittest.TestCase):
    def test_winerror_10048_message(self) -> None:
        exc = RuntimeError("[WinError 10048] 通常每个套接字地址只允许使用一次")
        msg = _friendly_llm_error(exc, "deepseek/deepseek-chat")
        self.assertIn("10048", msg)
        self.assertIn("deepseek/deepseek-chat", msg)

    def test_insufficient_balance_zh(self) -> None:
        raw = (
            'litellm.BadRequestError: DeepseekException - {"error":{"message":'
            '"Insufficient Balance (request_id: 54fcda1e)","type":"unknown_error",'
            '"code":"invalid_request_error"}}'
        )
        msg = _friendly_llm_error(RuntimeError(raw), "deepseek/deepseek-chat", "zh")
        self.assertIn("deepseek/deepseek-chat", msg)
        self.assertIn("余额", msg)
        self.assertNotIn("Insufficient Balance", msg)
        self.assertNotIn("request_id", msg)

    def test_insufficient_balance_en(self) -> None:
        raw = 'Error code: 402 - {"error":{"message":"insufficient_quota"}}'
        msg = _friendly_llm_error(RuntimeError(raw), "openai/gpt-4o-mini", "en")
        self.assertIn("balance", msg.lower())
        self.assertNotIn("insufficient_quota", msg)

    def test_insufficient_balance_case_insensitive(self) -> None:
        raw = "DeepseekException - Insufficient Balance"
        msg = _friendly_llm_error(RuntimeError(raw), "deepseek/deepseek-chat", "en")
        self.assertIn("insufficient", msg.lower())
        self.assertNotIn("DeepseekException", msg)

    def test_balance_error_is_not_retried(self) -> None:
        raw = 'BadRequestError: {"error":{"message":"Insufficient Balance"}}'
        self.assertFalse(_is_transient_network_error(RuntimeError(raw)))

    def test_timeout_still_retried(self) -> None:
        self.assertTrue(_is_transient_network_error(RuntimeError("Request timed out.")))


if __name__ == "__main__":
    unittest.main()
