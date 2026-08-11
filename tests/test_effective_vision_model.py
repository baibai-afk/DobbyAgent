import unittest

from agent.config import Settings, reset_settings


class TestEffectiveVisionModel(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_empty_vision_model_uses_default(self) -> None:
        settings = Settings(
            default_model="deepseek/deepseek-chat",
            vision_model="",
        )
        self.assertEqual(settings.effective_vision_model(), "deepseek/deepseek-chat")

    def test_legacy_gpt4o_without_openai_key_falls_back(self) -> None:
        settings = Settings(
            default_model="deepseek/deepseek-chat",
            vision_model="gpt-4o",
            openai_api_key=None,
            deepseek_api_key="sk-test",
        )
        self.assertEqual(settings.effective_vision_model(), "deepseek/deepseek-chat")

    def test_explicit_vision_model_is_respected(self) -> None:
        settings = Settings(
            default_model="deepseek/deepseek-chat",
            vision_model="openai/gpt-4o",
            openai_api_key="sk-test",
        )
        self.assertEqual(settings.effective_vision_model(), "openai/gpt-4o")


if __name__ == "__main__":
    unittest.main()
