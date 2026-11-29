from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

_GUI_DETACHED = __name__ == "__main__" and sys.stderr is None
_LOG_PATH = Path(__file__).resolve().parent / ".local" / "overlay.log"
if _GUI_DETACHED:
    _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    sys.stderr = _LOG_PATH.open("a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr


def _report_startup_error(message: str) -> None:
    try:
        _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with _LOG_PATH.open("a", encoding="utf-8") as log:
            log.write(message.rstrip() + "\n")
    except OSError:
        pass
    if os.name == "nt" and _GUI_DETACHED:
        try:
            ctypes.windll.user32.MessageBoxW(None, message, "橘落叶 启动失败", 0x10)
            return
        except Exception:
            pass
    if sys.stderr is not None:
        print(message, file=sys.stderr)


import httpx
from openai import OpenAI
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QComboBox, QFormLayout, QLabel, QPlainTextEdit, QToolButton

try:
    import ochiba
except BaseException as exc:
    _report_startup_error(f"{exc}\n\n请先运行 setup.bat 完成部署（详情见 {_LOG_PATH}）。")
    raise SystemExit(1) from exc

if str(ochiba.SPICA_ROOT) not in sys.path:
    sys.path.insert(0, str(ochiba.SPICA_ROOT))

from agent_tools.tts.adapters import TextOnlyTTSAdapter
from agent_tools.tts.schemas import TTSRequest
from agent_tools.visual import VisualDiffService
from ui.controllers.chat_stream_controller import ChatStreamController
from ui.qt_overlay import OverlayWindow
from voice import IrodoriVoice

PREFS_PATH = ochiba.LOCAL / "overlay_prefs.json"
VISUAL_CONFIG_PATH = ochiba.ROOT / "visual.yaml"
ICON_PATH = ochiba.ROOT / "assets" / "ochiba.ico"

_OCHIBA_INPUT_QSS = """
QFrame#inputPanel {
    background-color: rgba(255, 246, 245, 224);
    border: 1px solid rgba(224, 90, 107, 130);
}
QTextEdit#messageInput,
QLineEdit#messageInput {
    color: #3D1E26;
    placeholder-text-color: #805762;
    selection-background-color: rgba(224, 90, 107, 85);
}
QPushButton#sendButton {
    background-color: #E05A6B;
    color: #FFFDFC;
    border: none;
}
QPushButton#sendButton:hover {
    background-color: #CC495A;
}
QPushButton#sendButton:disabled {
    background-color: rgba(224, 90, 107, 90);
}
QPushButton#stopButton {
    background-color: #8E3140;
    color: #FFFDFC;
    border: none;
}
"""

_OCHIBA_CONTROLS_QSS = """
QFrame#windowControls QPushButton {
    background-color: rgba(255, 246, 245, 214);
    border: 1px solid rgba(224, 90, 107, 105);
    color: #6B2532;
}
QFrame#windowControls QPushButton:hover {
    background-color: rgba(224, 90, 107, 45);
}
QFrame#windowControls QPushButton#closeButton:hover {
    background-color: #D94B5C;
    color: #FFFFFF;
}
"""


class OchibaVisualService(VisualDiffService):
    """Adapts Spica's VisualDiffService so Ochiba assets outside SPICA_ROOT resolve directly."""

    def project_relative_path(self, path: Path | None) -> str | None:
        if path is None:
            return None
        return str(path.resolve())


class _OchibaChatStreamController(ChatStreamController):
    def __init__(self, *, on_reply_segment, **kwargs) -> None:
        super().__init__(**kwargs)
        self._on_reply_segment = on_reply_segment

    def _play_chunk_audio(self, unit) -> None:
        if unit.display_text:
            self._on_reply_segment(unit.display_text)
        super()._play_chunk_audio(unit)


class _OchibaWarmupWorker(QThread):
    status_changed = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, tts_adapter: IrodoriVoice, parent=None) -> None:
        super().__init__(parent)
        self._tts = tts_adapter

    def run(self) -> None:
        try:
            self.status_changed.emit("音声エンジンを準備しているところよ…少し待っててね。")
            res = self._tts.synthesize(TTSRequest(text="うん。"))
            audio_path = getattr(res, "audio_path", None)
            if audio_path:
                Path(audio_path).unlink(missing_ok=True)
            if getattr(res, "ok", False):
                self.finished_ok.emit("おかえりなさい。今日はどんなお話をしようか？")
            else:
                self.failed.emit(f"语音预热失败，可发送消息重试。{res.error}")
        except Exception as exc:
            self.failed.emit(f"音声の準備に失敗したわ：{exc}")


def _load_prefs(path: Path = PREFS_PATH) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_prefs(prefs: dict[str, Any], path: Path = PREFS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


class OchibaOverlayWindow(OverlayWindow):
    """Streamlined Spica overlay bound to 橘落叶 (dialogue, voice, and costume switching)."""

    def __init__(
        self,
        *,
        text_only: bool = False,
        warmup: bool = True,
        api_key_override: str | None = None,
        prefs_path: Path = PREFS_PATH,
        visual_config_path: Path = VISUAL_CONFIG_PATH,
    ) -> None:
        self._text_only = bool(text_only)
        self._enable_warmup = bool(warmup)
        self._api_key_override = api_key_override
        self._prefs_path = Path(prefs_path)
        self._visual_config_path = Path(visual_config_path)
        self._prefs: dict[str, Any] = _load_prefs(self._prefs_path)
        self.dialog_display_language = "zh" if self._prefs.get("dialog_display_language") == "zh" else "ja"
        self.portrait_view = "side" if self._prefs.get("portrait_view") == "side" else "front"
        self._loading_prefs = False
        self._settings_customized = False
        self._client = None
        self.tts_adapter = None
        self._sent_message = False
        self._closing = False
        super().__init__()
        self._close_retry = QTimer(self)
        self._close_retry.setSingleShot(True)
        self._close_retry.timeout.connect(self.close)
        self._configure_ochiba_ui()
        self._restore_saved_prefs()

    def _init_backend(self) -> None:
        self.host = None
        self.interlocutor_name = ochiba.INTERLOCUTOR_NAME
        self.visual_tool = OchibaVisualService(config_path=self._visual_config_path)
        self.tts_tool = None
        try:
            config, loaded_key = ochiba.load_config()
            config.character.dialog_display_language = self.dialog_display_language
            api_key = loaded_key if self._api_key_override is None else self._api_key_override
            self.tts_adapter = TextOnlyTTSAdapter() if self._text_only else IrodoriVoice(
                ochiba.TTS_ROOT, ochiba.LOCAL / "audio"
            )
            if not api_key:
                self.agent = None
                self.dialogue.set_dialogue_text("请在 .env 或环境变量中配置 OPENAI_API_KEY 以启用聊天。")
                return
            self._client = OpenAI(
                api_key=api_key,
                base_url=config.llm.base_url,
                http_client=httpx.Client(trust_env=False, timeout=15.0),
            )
            self.agent = ochiba.build_engine(
                config, self._client, self.tts_adapter, ochiba.LOCAL / "memory.sqlite3",
                visual_tool=self.visual_tool,
            )
            self._init_chat_stream_controller()
            self.interlocutor_name = self.agent.interlocutor_name
            self.dialogue.set_dialogue_text("……少し待っててね、今準備しているから。")
        except Exception as exc:
            self.agent = None
            self.dialogue.set_dialogue_text(f"初始化失败：{exc}")

    def _init_chat_stream_controller(self) -> None:
        if self.agent is None:
            self.chat_stream_controller = None
            return
        self.chat_stream_controller = _OchibaChatStreamController(
            parent=self,
            agent=self.agent,
            conversation_id_provider=lambda: self.conversation_id,
            visual_overrides_provider=self._visual_overrides,
            audio_controller=self.audio_controller,
            typewriter_controller=self.typewriter_controller,
            set_character_image=lambda image: self.set_character_image(Path(str(image))),
            set_busy=self.set_busy,
            on_chat_done=self._handle_chat_stream_done,
            on_error=self._handle_chat_error,
            apply_visual=self._apply_visual,
            on_reply_segment=lambda text: self._append_message(ochiba.CHARACTER_NAME, text),
        )
        self.interaction_controller.set_chat_stream_controller(self.chat_stream_controller)

    def send_message(self) -> None:
        if self._closing or self.chat_stream_controller is None:
            return
        message = self.input_panel.input.text().strip()
        if message:
            self._sent_message = True
            self.agent.config.character.dialog_display_language = self.dialog_display_language
            if not self._spica_has_transcript:
                self._append_message("你", message)
        super().send_message()

    def _show_warmup_status(self, message: str) -> None:
        if not self._sent_message and not self._closing:
            self.dialogue.set_dialogue_text(message)

    def _handle_chat_stream_done(self) -> None:
        # Spica calls set_busy(False) before clearing the stream state.
        self.input_panel.set_turn_active(False)
        super()._handle_chat_stream_done()

    def _start_startup_warmup(self) -> None:
        if self.agent is None:
            return
        if not self._enable_warmup or self._text_only:
            self._show_warmup_status("こんにちは。今日は何を話そうか？")
            return
        worker = _OchibaWarmupWorker(self.tts_adapter, self)
        self.startup_warmup_worker = worker
        worker.status_changed.connect(self._show_warmup_status)
        worker.finished_ok.connect(self._show_warmup_status)
        worker.failed.connect(self._show_warmup_status)
        worker.start()

    def _load_default_character(self) -> None:
        super()._load_default_character()
        self.dialogue.speaker_label.setText(ochiba.CHARACTER_NAME)

    def _apply_visual(self, visual: dict[str, Any]) -> None:
        dialog = visual.get("dialog") if isinstance(visual.get("dialog"), dict) else {}
        speaker = str(dialog.get("speaker") or ochiba.CHARACTER_NAME)
        self.dialogue.speaker_label.setText(speaker)

    def _configure_ochiba_ui(self) -> None:
        self.setWindowTitle(ochiba.CHARACTER_NAME)
        self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.dialogue.speaker_label.setText(ochiba.CHARACTER_NAME)
        self._configure_transcript()
        self.transcript.setPlaceholderText("发送的消息和橘落叶的回复会显示在这里。")
        self.input_panel.input.setPlaceholderText("和落叶聊聊…")
        self.input_panel.stop_button.setToolTip("停止落叶说话")
        self.window_controls.settings_button.setText("⚙︎")
        self.window_controls.companion_button.hide()
        self.input_panel.screenshot_button.hide()
        self.input_panel.voice_button.hide()
        self._layout_overlay()

    def _configure_transcript(self) -> None:
        self._spica_has_transcript = hasattr(self.dialogue, "transcript")
        if self._spica_has_transcript:
            self.reply_preview = self.dialogue.preview
            self.transcript = self.dialogue.transcript
            self.history_button = self.dialogue.expand_button
            return

        self.reply_preview = self.dialogue.text_label
        self.reply_preview.setTextFormat(Qt.TextFormat.PlainText)
        self.transcript = QPlainTextEdit(self.dialogue)
        self.transcript.setReadOnly(True)
        self.transcript.setMaximumBlockCount(160)
        self.transcript.hide()

        self.history_button = QToolButton(self.dialogue)
        self.history_button.setCheckable(True)
        self.history_button.setText("…")
        self.history_button.setAccessibleName("对话记录")
        self.history_button.setToolTip("展开或收起对话记录")
        self.history_button.toggled.connect(self.transcript.setVisible)
        self.history_button.toggled.connect(self.reply_preview.setHidden)

        layout = self.dialogue.layout()
        layout.insertWidget(1, self.history_button, 0, Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.transcript, 1)

    def _append_message(self, speaker: str, text: str) -> None:
        if self._spica_has_transcript:
            self.dialogue.append_message(speaker, text)
            return
        scroll = self.transcript.verticalScrollBar()
        position = scroll.value()
        follow = position >= scroll.maximum() - 1
        self.transcript.appendPlainText(f"{speaker}：{text}")
        scroll.setValue(scroll.maximum() if follow else position)

    def _apply_ochiba_widget_theme(self) -> None:
        # Widgets re-write inline stylesheets inside apply_scale(), so swap Spica's cyan accents here.
        if hasattr(self, "dialogue") and self.dialogue is not None:
            speaker_qss = self.dialogue.speaker_label.styleSheet()
            self.dialogue.speaker_label.setStyleSheet(
                speaker_qss.replace("#a7d8e7", "#F59AA6")
            )
        if hasattr(self, "input_panel") and self.input_panel is not None:
            qss = self.input_panel.styleSheet()
            for old, new in (
                ("#168FC5", "#E05A6B"),
                ("#168fc5", "#E05A6B"),
                ("#1997B5", "#CC495A"),
                ("#1997b5", "#CC495A"),
                ("#246989", "#D95567"),
                ("#3E8FB3", "#F08391"),
                ("#3e8fb3", "#F08391"),
                ("#72c8e8", "#F494A1"),
                ("#72C8E8", "#F494A1"),
                ("114, 200, 232", "224, 90, 107"),
                ("25, 151, 181", "224, 90, 107"),
            ):
                qss = qss.replace(old, new)
            self.input_panel.setStyleSheet(qss + "\n" + _OCHIBA_INPUT_QSS)
        if hasattr(self, "window_controls"):
            controls = self.window_controls
            controls.setStyleSheet(controls.styleSheet() + "\n" + _OCHIBA_CONTROLS_QSS)

    def _apply_ochiba_settings_theme(self) -> None:
        if self.settings_panel is not None:
            sqss = self.settings_panel.styleSheet()
            for old, new in (
                ("#eefaff", "#FFF7F6"),
                ("#EEFAFF", "#FFF7F6"),
                ("#d6eef9", "#FBE4E7"),
                ("#D6EEF9", "#FBE4E7"),
                ("#cdeaf8", "#F9D6DC"),
                ("#1997B5", "#D94B5C"),
                ("#1997b5", "#D94B5C"),
                ("#168FC5", "#E05A6B"),
                ("#168fc5", "#E05A6B"),
                ("#253744", "#3D1E26"),
                ("#a7e8ff", "#F4B4BC"),
                ("25, 151, 181", "224, 90, 107"),
                ("22, 143, 197", "224, 90, 107"),
            ):
                sqss = sqss.replace(old, new)
            self.settings_panel.setStyleSheet(sqss)

    def _apply_ui_scale(self) -> None:
        super()._apply_ui_scale()
        self._apply_ochiba_widget_theme()
        self._apply_ochiba_settings_theme()

    def _restore_saved_prefs(self) -> None:
        self._loading_prefs = True
        try:
            costume = self._prefs.get("selected_costume")
            if isinstance(costume, str) and costume in self.available_costumes:
                self.set_costume(costume)
            if "character_scale" in self._prefs:
                self.set_character_scale(float(self._prefs["character_scale"]))
            if "ui_scale" in self._prefs:
                self.set_overall_scale(float(self._prefs["ui_scale"]))
            if "typewriter_speed" in self._prefs:
                self.set_typewriter_speed(float(self._prefs["typewriter_speed"]))
            if "voice_volume" in self._prefs:
                self.set_spica_voice_volume(float(self._prefs["voice_volume"]))
            name = self._prefs.get("interlocutor_name")
            if isinstance(name, str) and name.strip() and name.strip() != self.interlocutor_name:
                self.set_interlocutor_name(name.strip())
        finally:
            self._loading_prefs = False

    def _persist_pref(self, key: str, value: Any) -> None:
        if self._loading_prefs:
            return
        self._prefs[key] = value
        _save_prefs(self._prefs, self._prefs_path)

    def set_costume(self, costume: str) -> None:
        super().set_costume(costume)
        if (costume or "").strip():
            self._persist_pref("selected_costume", costume.strip())

    def set_character_image(self, path: str | Path | None) -> None:
        if path and self.portrait_view == "side":
            front = Path(path)
            side = front.parent.parent / "侧面" / front.name
            if front.parent.name == "普通动作" and side.is_file():
                path = side
        super().set_character_image(path)

    def set_portrait_view(self, view: str) -> None:
        if view not in ("front", "side") or view == self.portrait_view:
            return
        self.portrait_view = view
        self._set_default_character_for_costume(self.selected_costume)
        self._persist_pref("portrait_view", view)

    def set_character_scale(self, scale: float) -> None:
        super().set_character_scale(scale)
        self._persist_pref("character_scale", self.character_scale)

    def set_overall_scale(self, scale: float) -> None:
        super().set_overall_scale(scale)
        self._persist_pref("ui_scale", self.ui_scale)

    def set_typewriter_speed(self, speed: float) -> None:
        super().set_typewriter_speed(speed)
        self._persist_pref("typewriter_speed", float(speed))

    def persist_spica_voice_volume(self) -> None:
        self._voice_volume_save_timer.stop()
        self._persist_pref("voice_volume", self.spica_voice_volume)

    def set_interlocutor_name(self, name: str) -> None:
        super().set_interlocutor_name(name)
        self._persist_pref("interlocutor_name", self.interlocutor_name)

    def set_dialog_display_language(self, language: str) -> None:
        self.dialog_display_language = language
        self._persist_pref("dialog_display_language", language)

    def open_settings_panel(self) -> None:
        super().open_settings_panel()
        if self.settings_panel is not None and not self._settings_customized:
            self._settings_customized = True
            self.settings_panel.findChild(QLabel, "settingsTitle").setText("橘落叶 · 设置")
            self.settings_panel.name_input.setPlaceholderText(ochiba.INTERLOCUTOR_NAME)
            dialogue_form = next(
                form for form in self.settings_panel.findChildren(QFormLayout)
                if form.getWidgetPosition(self.settings_panel.name_input)[0] >= 0
            )
            language_box = QComboBox(self.settings_panel)
            language_box.setObjectName("replyLanguageBox")
            language_box.addItem("中文", "zh")
            language_box.addItem("日文", "ja")
            language_box.setCurrentIndex(language_box.findData(self.dialog_display_language))
            language_box.currentIndexChanged.connect(
                lambda index: self.set_dialog_display_language(language_box.itemData(index))
            )
            dialogue_form.insertRow(1, "回复文字", language_box)
            costume_box = self.settings_panel.costume_box
            appearance_form = next(
                form for form in self.settings_panel.findChildren(QFormLayout)
                if form.getWidgetPosition(costume_box)[0] >= 0
            )
            view_box = QComboBox(self.settings_panel)
            view_box.setObjectName("portraitViewBox")
            view_box.addItem("正面", "front")
            view_box.addItem("侧面", "side")
            view_box.setCurrentIndex(view_box.findData(self.portrait_view))
            view_box.currentIndexChanged.connect(lambda index: self.set_portrait_view(view_box.itemData(index)))
            appearance_form.insertRow(appearance_form.getWidgetPosition(costume_box)[0] + 1, "立绘朝向", view_box)
            sections = getattr(self.settings_panel, "_sections", {})
            buttons = list(sections)
            if buttons:
                # Hide Spica's runtime-mode tab (game companion / STT / TTS switches).
                buttons[0].hide()
                sections[buttons[0]].hide()
                if len(buttons) > 1:
                    buttons[-1].setChecked(True)
            self.settings_panel.apply_scale(self.ui_scale)
            self._apply_ochiba_settings_theme()
            self._layout_overlay()

    def closeEvent(self, event) -> None:  # noqa: N802
        controller = self.chat_stream_controller
        if not self._closing:
            self._closing = True
            if controller is not None:
                controller.stop_current()

        workers = [self.startup_warmup_worker]
        if controller is not None:
            workers.extend(controller.retired_chat_workers)
        if any(worker is not None and worker.isRunning() for worker in workers):
            event.ignore()
            self.input_panel.setEnabled(False)
            self.dialogue.set_dialogue_text("正在结束后台任务…")
            self._close_retry.start(100)
            return

        self._close_retry.stop()
        super().closeEvent(event)
        if isinstance(self.tts_adapter, IrodoriVoice):
            self.tts_adapter.close()
        if self._client is not None:
            self._client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="橘落叶桌面聊天窗（复用 Spica Overlay）")
    parser.add_argument("--no-voice", action="store_true", help="纯文字模式，不启动 Irodori-TTS")
    parser.add_argument("--no-warmup", action="store_true", help="不在启动时预热 TTS")
    args = parser.parse_args()

    try:
        ochiba.LOCAL.mkdir(parents=True, exist_ok=True)
        app = QApplication.instance() or QApplication(sys.argv)
        text_only = args.no_voice or bool(IrodoriVoice.missing_files(ochiba.TTS_ROOT))
        window = OchibaOverlayWindow(text_only=text_only, warmup=not args.no_warmup)
        window.show()
        code = app.exec()
    except SystemExit:
        raise
    except Exception:
        _report_startup_error(f"启动橘落叶桌面窗口时发生异常：\n{traceback.format_exc()}")
        raise SystemExit(1)
    raise SystemExit(code)


if __name__ == "__main__":
    main()
