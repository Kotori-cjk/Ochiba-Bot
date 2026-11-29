"""Run the Spica conversation harness with Ochiba's character and voice."""

import argparse
import os
import sys
import winsound
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPICA_ROOT = Path(os.environ.get("OCHIBA_SPICA_ROOT", ROOT.parent / "Spica")).resolve()
TTS_ROOT = Path(os.environ.get("OCHIBA_TTS_ROOT", ROOT.parent / "tts")).resolve()
LOCAL = ROOT / ".local"
ROLE_CARD = ROOT / "system_prompt.md"
CHARACTER_NAME = "橘落叶"
INTERLOCUTOR_NAME = "話し相手"

if not (SPICA_ROOT / "spica").is_dir():
    raise SystemExit(f"未找到 Spica。请克隆到 {SPICA_ROOT}，或设置 OCHIBA_SPICA_ROOT。")
sys.path.insert(0, str(SPICA_ROOT))

import httpx
import yaml
from dotenv import dotenv_values
from openai import OpenAI

from agent_tools.tts.adapters.text_only import TextOnlyTTSAdapter
from memory.recent import RecentMemory
from memory.store import SQLiteMemoryStore
from spica.adapters.llm.openai_compatible import OpenAICompatibleAdapter
from spica.config.manager import ConfigManager
from spica.config.schema import AppConfig, CharacterConfig
from spica.config.secrets import load_secrets
from spica.conversation.prompt_builder import BILINGUAL_DISPLAY_RULES
from spica.core.chat_engine import ChatEngine
from spica.core.events import DoneEvent, ErrorEvent, UnitReadyEvent, UnitTextReadyEvent
from spica.runtime.services import AgentServices

from voice import IrodoriVoice


class OchibaModel(OpenAICompatibleAdapter):
    def stream(self, prompt, *, model, state):
        # Replace the two Spica-specific sections at the model boundary. The
        # harness still handles role-card text, memory, turn context and parsing.
        header, profile_marker, body = prompt.partition("\n\n[CHARACTER_PROFILE]\n\n")
        before_rel, rel_marker, after_rel = body.partition("\n\n[INTERLOCUTOR_PROFILE]\n\n")
        _, mem_marker, after_mem = after_rel.partition("\n\n[LONG_TERM_MEMORY]")
        if not header.startswith("[SYSTEM]\n\n") or not profile_marker or not rel_marker or not mem_marker:
            raise RuntimeError("Spica 的提示词结构已变更，需要更新 OchibaModel。")

        body = before_rel + mem_marker + after_mem
        bilingual = BILINGUAL_DISPLAY_RULES in header
        answer_example = "おはよう。⟦早上好。⟧" if bilingual else "おはよう。"
        reply_format = (
            '[REPLY_FORMAT]\n\n请用适合朗读的自然日语回答，只输出一个 JSON 对象。'
            f'格式为 {{"answer": "{answer_example}", "emotion": "happy | angry | sad | surprised", '
            '"emotion_reason": "情绪理由"}。'
        )
        if bilingual:
            reply_format += "\n每句日语后紧跟该句的简体中文翻译，并用 ⟦⟧ 括起。"
        return super().stream(reply_format + profile_marker + body, model=model, state=state)


def load_config():
    config_file = SPICA_ROOT / "data" / "config" / "app.yaml"
    env_file = ROOT / ".env"
    loaded = load_secrets(
        with_environment_snapshot=True,
        repo_env_path=env_file if env_file.is_file() else None,
        prime_process=False,
    )
    raw = {}
    if config_file.is_file():
        raw = yaml.safe_load(config_file.read_text(encoding="utf-8-sig")) or {}
    source = ConfigManager(config_file).resolve_snapshot(raw, loaded.environment_snapshot).to_app_config()
    llm_config = source.llm
    if env_file.is_file() and not loaded.environment_snapshot.get("OPENAI_BASE_URL"):
        env_values = dotenv_values(env_file)
        if "OPENAI_BASE_URL" in env_values and not (env_values.get("OPENAI_BASE_URL") or "").strip():
            llm_config = llm_config.model_copy(update={"base_url": None})
    role_card_text = ROLE_CARD.read_text(encoding="utf-8-sig").strip()
    config = AppConfig(
        llm=llm_config,
        memory=source.memory,
        stream=source.stream,
        character=CharacterConfig(
            character_id="ochiba",
            character_name=CHARACTER_NAME,
            interlocutor_name=INTERLOCUTOR_NAME,
            character_profile=role_card_text,
            profile_override=role_card_text,
        ),
    )
    return config, loaded.secrets.openai_api_key


def build_engine(config, client, tts, db_path, *, visual_tool=None):
    services = AgentServices(
        llm_client=client,
        llm_adapter=OchibaModel(client, reasoning_effort=config.llm.reasoning_effort),
        tts_adapter=tts,
        visual_tool=visual_tool,
        memory_store=SQLiteMemoryStore(db_path),
        recent_memory=RecentMemory(max_turns=config.memory.recent_memory_turns),
        config={"model": config.llm.model, "interlocutor_name": INTERLOCUTOR_NAME},
        effective_platform="windows",
    )
    return ChatEngine(services, config)


def run_turn(engine, user_text, *, play):
    shown_text = False
    ok = True
    print(f"{CHARACTER_NAME}：", flush=True)
    for event in engine.stream_voice_runtime(user_text):
        if isinstance(event, UnitTextReadyEvent):
            print(event.display_text, flush=True)
            shown_text = True
        elif isinstance(event, UnitReadyEvent):
            if event.audio_error:
                print(f"语音生成失败。{event.audio_error}", file=sys.stderr)
                ok = False
            elif event.audio_path:
                if play:
                    winsound.PlaySound(event.audio_path, winsound.SND_FILENAME)
                else:
                    print(f"  {event.audio_path}", flush=True)
        elif isinstance(event, DoneEvent) and not shown_text:
            print(event.answer, flush=True)
        elif isinstance(event, ErrorEvent):
            print(event.message, file=sys.stderr)
            return False
    return ok


def main():
    parser = argparse.ArgumentParser(description="橘落叶日语语音对话")
    parser.add_argument("--text", help="执行单轮对话")
    parser.add_argument("--text-only", action="store_true", help="只输出文本")
    parser.add_argument("--no-play", action="store_true", help="生成 WAV 并打印路径")
    args = parser.parse_args()

    config, api_key = load_config()
    if not api_key:
        parser.exit(1, "请在 .env 或环境变量中设置 OPENAI_API_KEY。\n")

    voice = None
    if not args.text_only:
        missing = IrodoriVoice.missing_files(TTS_ROOT)
        if not missing:
            voice = IrodoriVoice(TTS_ROOT, LOCAL / "audio")
        elif args.no_play:
            parser.exit(1, f"语音依赖缺失：{missing[0]}\n")
        else:
            print("语音依赖尚未配置，已进入纯文字模式。", file=sys.stderr)
    try:
        with OpenAI(
            api_key=api_key,
            base_url=config.llm.base_url,
            http_client=httpx.Client(trust_env=False, timeout=15),
        ) as client:
            engine = build_engine(config, client, voice or TextOnlyTTSAdapter(), LOCAL / "memory.sqlite3")
            if args.text is not None:
                if not args.text.strip():
                    parser.error("--text 需要非空文本")
                return 0 if run_turn(engine, args.text.strip(), play=not args.no_play) else 1
            while True:
                user_text = input("你：").strip()
                if user_text.lower() in {"/exit", "/quit"}:
                    break
                if user_text:
                    run_turn(engine, user_text, play=not args.no_play)
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        if voice is not None:
            voice.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
