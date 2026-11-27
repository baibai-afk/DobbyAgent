import unittest

from agent.tools.ask_user import (
    AskUserTool,
    normalize_ask_user_arguments,
    normalize_ask_user_questions,
    summarize_ask_user_arguments,
)


class TestAskUserTool(unittest.TestCase):
    def test_summarize_single_question(self):
        self.assertEqual(
            summarize_ask_user_arguments({"question": "Which?"}),
            "Which?",
        )

    def test_summarize_questions_array(self):
        text = summarize_ask_user_arguments(
            {
                "questions": [
                    {"question": "First"},
                    {"question": "Second", "options": ["a", "b"]},
                ]
            }
        )
        self.assertIn("1. First", text)
        self.assertIn("2. Second", text)

    def test_schema_allows_options(self):
        schema = AskUserTool().parameters_schema()
        self.assertIn("options", schema["properties"])
        self.assertIn("questions", schema["properties"])

    def test_normalize_question_strings(self):
        """Models often send `questions` as an array of plain strings."""
        self.assertEqual(
            normalize_ask_user_questions({"questions": ["Env?", "Model?"]}),
            [{"question": "Env?"}, {"question": "Model?"}],
        )

    def test_normalize_questions_as_json_string(self):
        self.assertEqual(
            normalize_ask_user_questions({"questions": '[{"question": "Nested?"}]'}),
            [{"question": "Nested?"}],
        )

    def test_normalize_option_objects(self):
        self.assertEqual(
            normalize_ask_user_questions(
                {"question": "Pick", "options": [{"label": "A"}, {"value": "B"}]}
            ),
            [{"question": "Pick", "options": ["A", "B"]}],
        )

    def test_normalize_alternative_question_keys(self):
        self.assertEqual(
            normalize_ask_user_questions({"questions": [{"text": "via text"}]}),
            [{"question": "via text"}],
        )

    def test_normalize_recovers_truncated_raw_arguments(self):
        """Arguments that failed json.loads end up as {"raw": ...}; recover the text."""
        recovered = normalize_ask_user_questions(
            {"raw": '{"questions": [{"question": "Recovered?'}
        )
        self.assertEqual(recovered, [{"question": "Recovered?"}])

    def test_normalize_returns_canonical_payload(self):
        self.assertEqual(
            normalize_ask_user_arguments({"questions": ["Only?"]}),
            {"questions": [{"question": "Only?"}]},
        )
        self.assertEqual(normalize_ask_user_arguments({"unrelated": 1}), {})

    def test_summarize_string_questions(self):
        self.assertEqual(
            summarize_ask_user_arguments({"questions": ["甲", "乙"]}),
            "1. 甲\n2. 乙",
        )


if __name__ == "__main__":
    unittest.main()
