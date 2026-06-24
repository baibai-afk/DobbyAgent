import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.push.models import PushChannel, PushMessage
from agent.push.dingtalk import send_dingtalk
from agent.push.dispatcher import dispatch_push, send_to_channel
from agent.push.webhook import send_webhook


class TestPushChannels(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.push.webhook.httpx.post")
    def test_webhook_send(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200, text="ok")
        channel = PushChannel(id="w1", type="webhook", name="Ops", config={"url": "https://example.com/hook"})
        result = send_webhook(channel, PushMessage(title="T", body="B"))
        self.assertTrue(result.success)

    @patch("agent.push.dingtalk.httpx.post")
    def test_dingtalk_send(self, mock_post):
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"errcode": 0},
            text="ok",
        )
        channel = PushChannel(
            id="d1",
            type="dingtalk",
            name="Team",
            config={"webhook": "https://oapi.dingtalk.com/robot/send?access_token=x"},
        )
        result = send_dingtalk(channel, PushMessage(title="T", body="B"))
        self.assertTrue(result.success)

    @patch("agent.push.dispatcher.send_to_channel")
    def test_dispatch_multiple(self, mock_send):
        mock_send.return_value = MagicMock(
            channel_id="a",
            channel_type="webhook",
            success=True,
            message="sent",
            to_dict=lambda: {"success": True},
        )
        with patch("agent.push.dispatcher.get_channel") as mock_get:
            mock_get.side_effect = [
                PushChannel(id="a", type="webhook", name="A", config={"url": "http://x"}),
                PushChannel(id="b", type="webhook", name="B", config={"url": "http://y"}),
            ]
            results = dispatch_push(["a", "b"], PushMessage(title="T", body="B"))
        self.assertEqual(len(results), 2)


if __name__ == "__main__":
    unittest.main()
