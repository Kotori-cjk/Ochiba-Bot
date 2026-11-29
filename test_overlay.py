import gc
import json
import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from time import monotonic
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

import ochiba
from overlay import IrodoriVoice, OchibaOverlayWindow, OchibaVisualService
from agent_tools.tts.schemas import TTSResult


class OchibaOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(gc.collect)
        self.local = Path(directory.name)
        local_patch = patch.object(ochiba, "LOCAL", self.local)
        local_patch.start()
        self.addCleanup(local_patch.stop)

    def _make_window(self, tmpdir: Path, *, text_only: bool = True, api_key: str = "", warmup=False):
        prefs = Path(tmpdir) / "prefs.json"
        window = OchibaOverlayWindow(
            text_only=text_only,
            warmup=warmup,
            api_key_override=api_key,
            prefs_path=prefs,
        )
        window.show()
        self.app.processEvents()
        self.addCleanup(window.close)
        return window, prefs

    def test_visual_service_discovers_uniform_and_furisode(self):
        visual = OchibaVisualService(ochiba.ROOT / "visual.yaml")
        costumes = visual.list_costume_sets()
        self.assertEqual(costumes, ["制服", "振袖"])
        for costume in costumes:
            img = visual.resolve_expression_image(costume, "normal", "000")
            self.assertIsNotNone(img)
            self.assertTrue(img.exists())
            rel = visual.project_relative_path(img)
            self.assertEqual(Path(rel), img.resolve())

    def test_overlay_renders_portraits_costume_switch_and_clean_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            window, prefs = self._make_window(Path(tmp), text_only=True, api_key="test-key")
            self.assertEqual(window.windowTitle(), "橘落叶")
            self.assertEqual(window.dialogue.speaker_label.text(), "橘落叶")
            self.assertEqual(window.input_panel.input.placeholderText(), "和落叶聊聊…")
            self.assertEqual(window.input_panel.stop_button.toolTip(), "停止落叶说话")
            self.assertEqual(window.available_costumes, ["制服", "振袖"])
            self.assertEqual(window.selected_costume, "制服")
            self.assertIsNotNone(window.current_pixmap)
            self.assertFalse(window.current_pixmap.isNull())

            # Unwanted Spica modules remain hidden in Ochiba mode.
            self.assertTrue(window.window_controls.companion_button.isHidden())
            self.assertTrue(window.input_panel.screenshot_button.isHidden())
            self.assertTrue(window.input_panel.voice_button.isHidden())

            # Settings panel opens cleanly without runtime tab and lists costumes.
            window.open_settings_panel()
            self.app.processEvents()
            panel = window.settings_panel
            self.assertIsNotNone(panel)
            self.assertTrue(panel.isVisible())
            sections = getattr(panel, "_sections", {})
            if sections:
                runtime_button = next(iter(sections))
                self.assertTrue(runtime_button.isHidden())
                self.assertFalse(sections[runtime_button].isVisible())
            self.assertFalse(window.transcript.isVisible())
            window.history_button.click()
            self.assertTrue(window.transcript.isVisible())
            window.history_button.click()
            self.assertFalse(window.transcript.isVisible())
            self.assertEqual(
                [panel.costume_box.itemText(i) for i in range(panel.costume_box.count())],
                ["制服", "振袖"],
            )

            # Switch costume live and verify persistence.
            first_key = window.current_pixmap_cache_key
            panel.costume_box.setCurrentText("振袖")
            self.app.processEvents()
            self.assertEqual(window.selected_costume, "振袖")
            self.assertNotEqual(window.current_pixmap_cache_key, first_key)
            self.assertIn('"selected_costume": "振袖"', prefs.read_text(encoding="utf-8"))

            # Reopen in a second window to verify costume preference restoration.
            window2, _ = self._make_window(Path(tmp), text_only=True, api_key="test-key")
            self.assertEqual(window2.selected_costume, "振袖")

    def test_send_button_streams_reply_with_renamed_interlocutor_and_selected_costume(self):
        config, _ = ochiba.load_config()
        self.assertIn("橘落叶", config.character.character_profile)
        self.assertIn("共感", config.character.character_profile)

        captured_prompts = []

        class _CaptureModel(ochiba.OchibaModel):
            def stream(self, prompt, *, model, state):
                # Validate that OchibaModel's own strip/format logic accepts renamed interlocutors.
                def _inner_stream(rewritten_prompt, *, model, state):
                    captured_prompts.append(rewritten_prompt)
                    return iter(['{"answer": "おかえりなさい。", "emotion": "happy", "emotion_reason": "嬉しい"}'])

                with patch.object(ochiba.OpenAICompatibleAdapter, "stream", side_effect=_inner_stream):
                    return super().stream(prompt, model=model, state=state)

        import overlay

        with patch.object(overlay, "OpenAI"), patch.object(
            ochiba, "load_config", return_value=(config, "fake-key")
        ), patch.object(ochiba, "OchibaModel", _CaptureModel):
            window, _ = self._make_window(self.local, api_key="fake-key")
            window.set_interlocutor_name("陸くん")
            window.set_costume("振袖")
            window.input_panel.input.setText("ただいま")
            window.input_panel.send_button.click()
            worker = window.chat_stream_controller.chat_worker
            self.assertIsNotNone(worker, "Clicking Send must start the chat worker")
            self.assertTrue(window.input_panel.stop_button.isVisible())
            events = {}
            worker.stream_event.connect(lambda kind, data: events.update({kind: data}))

            deadline = monotonic() + 5
            while ("done" not in events or window.chat_stream_controller.is_busy()) and monotonic() < deadline:
                QTest.qWait(20)

            self.assertEqual(window.transcript.toPlainText().splitlines(), ["你：ただいま", "橘落叶：おかえりなさい。"])
            self.assertFalse(window.chat_stream_controller.is_busy())
            self.assertTrue(window.input_panel.stop_button.isHidden())
            window._show_warmup_status("準備できたわ。")
            self.assertIn("おかえりなさい。", window.reply_preview.text())
            self.assertEqual(len(captured_prompts), 1)
            prompt = captured_prompts[0]
            self.assertTrue(prompt.startswith("[REPLY_FORMAT]\n\n"))
            self.assertIn("[CHARACTER_PROFILE]", prompt)
            self.assertIn("橘落叶", prompt)
            self.assertNotIn("[INTERLOCUTOR_PROFILE]", prompt)
            self.assertNotIn("[SYSTEM]\n\n", prompt)

            self.assertIn("unit_text_ready", events)
            self.assertIn("done", events)
            visual = events["unit_visual_ready"]
            self.assertEqual(visual["visual"]["costume"], "振袖")
            self.assertTrue(Path(visual["cue"]["image_path"]).exists())

    def test_close_waits_for_warmup_without_blocking_the_window(self):
        started = Event()
        release = Event()

        def synthesize(request):
            started.set()
            release.wait(5)
            return TTSResult(ok=True, provider="fake")

        with patch.object(IrodoriVoice, "synthesize", side_effect=synthesize):
            window, _ = self._make_window(self.local, text_only=False, api_key="fake-key", warmup=True)
            try:
                self.assertTrue(started.wait(2))
                self.assertFalse(window.close())
                self.assertFalse(window.input_panel.isEnabled())
            finally:
                release.set()
                deadline = monotonic() + 3
                while window.isVisible() and monotonic() < deadline:
                    QTest.qWait(20)
            self.assertFalse(window.isVisible())
            self.assertFalse(window.startup_warmup_worker.isRunning())

    def test_reply_language_persists_and_only_changes_displayed_text(self):
        japanese = "おはよう。"
        chinese = "早上好。"
        prompts = []
        spoken = []

        def stream(prompt, *, model, state):
            prompts.append(prompt)
            answer = japanese + f"⟦{chinese}⟧" if "[OUTPUT_FORMAT_REMINDER]" in prompt else japanese
            return iter([json.dumps({"answer": answer, "emotion": "happy", "emotion_reason": "挨拶"})])

        def synthesize(request):
            spoken.append(request.text)
            return TTSResult(ok=True, provider="fake")

        with patch("overlay.OpenAI"), patch.object(
            ochiba.OpenAICompatibleAdapter, "stream", side_effect=stream
        ), patch.object(IrodoriVoice, "synthesize", side_effect=synthesize):
            window, prefs = self._make_window(self.local, text_only=False, api_key="fake-key")
            window.open_settings_panel()
            language_box = window.settings_panel.findChild(QComboBox, "replyLanguageBox")
            self.assertEqual(language_box.currentText(), "日文")

            for language, answer in [("中文", chinese), ("日文", japanese)]:
                with self.subTest(language=language):
                    language_box.setCurrentText(language)
                    window.input_panel.input.setText("あいさつして")
                    window.input_panel.send_button.click()
                    controller = window.chat_stream_controller
                    self.assertTrue(controller.is_busy())
                    deadline = monotonic() + 5
                    while controller.is_busy() and monotonic() < deadline:
                        QTest.qWait(20)
                    self.assertFalse(controller.is_busy())
                    self.assertIn(answer, window.reply_preview.text())
                    history = window.transcript.toPlainText()
                    self.assertIn(answer, history)
                    self.assertNotIn("⟦", history)
                    if language == "中文":
                        self.assertNotIn(japanese, history)

            self.assertEqual(spoken, [japanese, japanese])
            self.assertIn("おはよう。⟦早上好。⟧", prompts[0])
            self.assertNotIn("[OUTPUT_FORMAT_REMINDER]", prompts[1])
            language_box.setCurrentText("中文")
            self.assertEqual(json.loads(prefs.read_text(encoding="utf-8"))["dialog_display_language"], "zh")
            window.close()
            reopened, _ = self._make_window(self.local)
            reopened.open_settings_panel()
            self.assertEqual(reopened.settings_panel.findChild(QComboBox, "replyLanguageBox").currentText(), "中文")


if __name__ == "__main__":
    unittest.main()
