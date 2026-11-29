import gc
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ochiba
import httpx
from openai import OpenAI

from agent_tools.tts.adapters.text_only import TextOnlyTTSAdapter
from spica.config.schema import AppConfig, CharacterConfig
from spica.core.events import DoneEvent, ErrorEvent


class PromptTest(unittest.TestCase):
    def test_loads_ochiba_env_without_spica_app_yaml(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text(
                "OPENAI_API_KEY=test-key\nOPENAI_BASE_URL=https://example.invalid/v1\nMODEL=test-model\n",
                encoding="utf-8",
            )
            with patch.object(ochiba, "ROOT", root), patch.object(
                ochiba, "SPICA_ROOT", root / "Spica"
            ), patch.dict(os.environ, clear=True):
                config, api_key = ochiba.load_config()

        self.assertEqual(config.llm.base_url, "https://example.invalid/v1")
        self.assertEqual(config.llm.model, "test-model")
        self.assertEqual(api_key, "test-key")

    def test_role_card_and_recent_context_reach_the_chat_model(self):
        prompts = []
        answer = json.dumps({"answer": "おはよう。", "emotion": "happy", "emotion_reason": "挨拶"})

        def reply(request):
            self.assertTrue(request.url.path.endswith("/chat/completions"))
            body = json.loads(request.content)
            self.assertNotIn("tools", body)
            prompts.append(body["messages"][0]["content"])
            chunk = json.dumps({"choices": [{"index": 0, "delta": {"content": answer}}]})
            return httpx.Response(
                200,
                text=f"data: {chunk}\n\ndata: [DONE]\n\n",
                headers={"Content-Type": "text/event-stream"},
            )

        config = AppConfig(character=CharacterConfig(
            character_id="ochiba",
            character_name=ochiba.CHARACTER_NAME,
            interlocutor_name=ochiba.INTERLOCUTOR_NAME,
        ))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # sqlite3 connection context managers commit but do not close the handle.
        self.addCleanup(gc.collect)
        with OpenAI(
            api_key="test",
            base_url="https://deepseek.test/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(reply)),
        ) as client:
            db_path = Path(directory.name) / "memory.sqlite3"
            role_card = "橘落叶喜欢在下雨天读书。"
            for profile, conversation_id in (("", "blank"), (role_card, "filled")):
                config.character.character_profile = profile
                engine = ochiba.build_engine(config, client, TextOnlyTTSAdapter(), db_path)
                for sentence in ("今日が誕生日なんです。", "何か一言くれる？"):
                    events = list(engine.stream_voice_runtime(sentence, conversation_id=conversation_id))
                    self.assertFalse(any(isinstance(event, ErrorEvent) for event in events), events)
                    self.assertIsInstance(events[-1], DoneEvent)
                    self.assertEqual(events[-1].answer, "おはよう。")
                for prompt in prompts[-2:]:
                    self.assertIn(f"[CHARACTER_PROFILE]\n\n{profile}\n\n[LONG_TERM_MEMORY]", prompt)
                    self.assertNotIn("[INTERLOCUTOR_PROFILE]", prompt)
                    self.assertNotIn("[SYSTEM]", prompt)
                self.assertIn("今日が誕生日なんです。", prompts[-1].split("[RECENT_CONTEXT]", 1)[1])
        self.assertEqual(len(prompts), 4)


if __name__ == "__main__":
    unittest.main()
