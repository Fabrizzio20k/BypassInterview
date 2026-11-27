import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.deepseek import ANSWER_COMPLETE, fetch_answer


MESSAGES = [{"role": "system", "content": "Sé breve."}, {"role": "user", "content": "Pregunta"}]


class ProvidersTest(unittest.TestCase):
    def test_openai_compatible_providers_stream_from_their_own_endpoints(self):
        cases = [
            ("deepseek", "sk-" + "a" * 32, "https://api.deepseek.com", "deepseek-flash"),
            ("chatgpt", "sk-proj-test", "https://api.openai.com/v1", "gpt-5-mini"),
        ]
        for provider, key, endpoint, model in cases:
            with self.subTest(provider=provider), patch("app.deepseek.OpenAI") as factory:
                client = factory.return_value.__enter__.return_value
                stream = client.chat.completions.create.return_value.__enter__.return_value
                choice = SimpleNamespace(finish_reason="stop", delta=SimpleNamespace(content="Respuesta"))
                stream.__iter__.return_value = [SimpleNamespace(choices=[choice])]
                emit = Mock()
                fetch_answer(key, MESSAGES, emit, provider, model, "high")
                self.assertEqual(factory.call_args.kwargs["base_url"], endpoint)
                self.assertEqual(client.chat.completions.create.call_args.kwargs["model"], model)
                self.assertEqual(
                    client.chat.completions.create.call_args.kwargs["reasoning_effort"],
                    "max" if provider == "deepseek" else "high",
                )
                self.assertEqual([call.args for call in emit.call_args_list], [
                    ("text", "Respuesta"), ("done", ANSWER_COMPLETE),
                ])

    def test_claude_sends_system_prompt_separately_and_streams_text(self):
        with patch("app.deepseek.anthropic.Anthropic") as factory:
            client = factory.return_value.__enter__.return_value
            client.messages.stream.return_value.__enter__.return_value.text_stream = ["Respuesta"]
            emit = Mock()
            fetch_answer("sk-ant-test", MESSAGES, emit, "claude", "claude-haiku-5-5", "medium")
            self.assertEqual(factory.call_args.kwargs["base_url"], "https://api.anthropic.com")
            self.assertEqual(client.messages.stream.call_args.kwargs["system"], "Sé breve.")
            self.assertEqual(client.messages.stream.call_args.kwargs["messages"], MESSAGES[1:])
            self.assertEqual(client.messages.stream.call_args.kwargs["output_config"], {"effort": "medium"})
            self.assertEqual([call.args for call in emit.call_args_list], [
                ("text", "Respuesta"), ("done", ANSWER_COMPLETE),
            ])

    def test_mismatched_key_never_reaches_the_sdk(self):
        with patch("app.deepseek.OpenAI") as factory:
            emit = Mock()
            fetch_answer("sk-ant-test", MESSAGES, emit, "chatgpt", "gpt-5-mini", "low")
            factory.assert_not_called()
            emit.assert_called_once_with("done", "Ingresa una clave API de ChatGPT.")
