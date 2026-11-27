import unittest
from unittest.mock import patch

from agent.custom_models import (
    litellm_extras_for_model,
    merge_custom_models_patch,
    normalize_custom_model_entry,
    probe_model_connectivity,
    public_custom_models,
)


class TestCustomModels(unittest.TestCase):
    def test_normalize_string_entry(self) -> None:
        entry = normalize_custom_model_entry("ollama/llama3")
        self.assertEqual(entry, {"model": "ollama/llama3", "label": "", "api_base": "", "api_key": ""})

    def test_normalize_dict_entry(self) -> None:
        entry = normalize_custom_model_entry(
            {
                "model": "openai/gpt-4o",
                "label": "Gateway GPT",
                "api_base": "http://localhost:8080/v1",
                "api_key": "sk-test",
            }
        )
        self.assertEqual(entry["model"], "openai/gpt-4o")
        self.assertEqual(entry["api_base"], "http://localhost:8080/v1")

    def test_merge_preserves_existing_api_key(self) -> None:
        existing = [{"model": "ollama/llama3", "label": "", "api_base": "", "api_key": "secret"}]
        merged = merge_custom_models_patch(
            existing,
            [{"model": "ollama/llama3", "label": "Local", "api_base": "http://localhost:11434"}],
        )
        self.assertEqual(merged[0]["api_key"], "secret")
        self.assertEqual(merged[0]["api_base"], "http://localhost:11434")

    @patch("agent.custom_models.get_custom_models")
    def test_litellm_extras_for_model(self, mock_get) -> None:
        mock_get.return_value = [
            {
                "model": "openai/custom",
                "label": "",
                "api_base": "http://localhost:8080/v1",
                "api_key": "sk-local",
            }
        ]
        extras = litellm_extras_for_model("openai/custom")
        self.assertEqual(extras["api_base"], "http://localhost:8080/v1")
        self.assertEqual(extras["api_key"], "sk-local")

    @patch("agent.custom_models.get_custom_models")
    def test_public_custom_models_masks_key(self, mock_get) -> None:
        mock_get.return_value = [
            {"model": "openai/custom", "label": "X", "api_base": "", "api_key": "sk-abcdefghij"}
        ]
        public = public_custom_models()
        self.assertTrue(public[0]["api_key_configured"])
        self.assertIn("****", public[0]["api_key_masked"] or "")

    @patch("litellm.completion")
    def test_model_connectivity_success(self, mock_completion) -> None:
        class _Msg:
            content = "OK"

        class _Choice:
            message = _Msg()

        class _Resp:
            choices = [_Choice()]

        mock_completion.return_value = _Resp()
        result = probe_model_connectivity("gpt-4o-mini")
        self.assertTrue(result["ok"])
        self.assertEqual(result["reply"], "OK")


class TestDesktopModelTest(unittest.TestCase):
    def setUp(self) -> None:
        from agent.config import reset_settings
        from agent.desktop import chat as chat_mod

        reset_settings()
        chat_mod._runtimes.clear()
        from agent.desktop.api import create_app
        from fastapi.testclient import TestClient

        self.client = TestClient(create_app())

    @patch("agent.desktop.routes_settings.probe_model_connectivity")
    def test_api_test_model(self, mock_test) -> None:
        mock_test.return_value = {"ok": True, "model": "gpt-4o-mini", "reply": "OK"}
        res = self.client.post("/api/settings/test-model", json={"model": "gpt-4o-mini"})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["ok"])


if __name__ == "__main__":
    unittest.main()
