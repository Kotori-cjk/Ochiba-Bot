"""Run Irodori in its own Python environment while keeping its model warm."""

import csv
import json
import logging
import math
import os
import subprocess
import sys
import threading
import traceback
from contextlib import redirect_stdout
from pathlib import Path
from uuid import uuid4

WORKER_PYTHON = Path("Irodori-TTS/.venv/Scripts/python.exe")
MODEL_PATH = Path("models/Irodori-TTS-v4.1-Small/model.safetensors")
CODEC_PATH = Path("models/Semantic-DACVAE-Japanese-32dim/weights.pth")
REFERENCE_LIST = Path("voices/tachibana_ochiba/references.tsv")
BUNDLED_REFERENCE_LIST = Path(__file__).resolve().parent / REFERENCE_LIST
logger = logging.getLogger(__name__)


def _reference_manifest(tts_root):
    manifest = tts_root / REFERENCE_LIST
    if not manifest.exists() and BUNDLED_REFERENCE_LIST.is_file():
        return BUNDLED_REFERENCE_LIST
    return manifest


class IrodoriVoice:
    name = "irodori_ochiba"

    def __init__(self, tts_root, output_dir):
        self.tts_root = tts_root
        self.output_dir = output_dir
        self.log_path = output_dir.parent / "irodori.log"
        self.process = None
        self.lock = threading.Lock()

    @staticmethod
    def load_references(tts_root):
        manifest = _reference_manifest(tts_root)
        references = []
        try:
            with manifest.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream, delimiter="\t", strict=True):
                    wav_rel = (row.get("wav") or "").strip()
                    if wav_rel:
                        references.append(manifest.parent / wav_rel)
        except FileNotFoundError:
            return []
        except (OSError, UnicodeError, csv.Error) as exc:
            logger.warning("无法读取参考音频清单 %s，请检查文件权限和 UTF-8 格式：%s", manifest, exc)
            return []
        return references

    @staticmethod
    def missing_files(tts_root):
        missing = [
            tts_root / path
            for path in (WORKER_PYTHON, MODEL_PATH, CODEC_PATH)
            if not (tts_root / path).is_file()
        ]
        references = IrodoriVoice.load_references(tts_root)
        if not references:
            missing.append(_reference_manifest(tts_root))
        else:
            missing.extend(path for path in references if not path.is_file())
        return missing

    def synthesize(self, request):
        from agent_tools.tts.schemas import TTSResult

        output = self.output_dir / f"{uuid4().hex}.wav"
        with self.lock:
            try:
                if self.process is None or self.process.poll() is not None:
                    self._close_worker()
                    self.output_dir.mkdir(parents=True, exist_ok=True)
                    python = self.tts_root / WORKER_PYTHON
                    with self.log_path.open("a", encoding="utf-8") as log:
                        self.process = subprocess.Popen(
                            [str(python), "-B", "-X", "utf8", "-u", __file__, str(self.tts_root)],
                            stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,
                            stderr=log,
                            text=True,
                            encoding="utf-8",
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                        )

                message = {"text": request.text, "output": str(output)}
                self.process.stdin.write(json.dumps(message) + "\n")
                self.process.stdin.flush()
                reply = json.loads(self.process.stdout.readline())
            except (OSError, ValueError) as exc:
                self._close_worker()
                return TTSResult(ok=False, provider=self.name, error=f"{exc}｜日志 {self.log_path}")

        if "error" in reply:
            return TTSResult(ok=False, provider=self.name, error=f"{reply['error']}｜日志 {self.log_path}")
        return TTSResult(
            ok=True,
            provider=self.name,
            audio_path=str(output),
            sample_rate=reply["sample_rate"],
            duration_ms=reply["duration_ms"],
        )

    def _close_worker(self):
        process = self.process
        if process is None:
            return
        self.process = None
        try:
            process.stdin.close()
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait()
        finally:
            process.stdout.close()

    def close(self):
        with self.lock:
            self._close_worker()


def worker(tts_root):
    models = tts_root / "models"
    manifest = _reference_manifest(tts_root)
    os.environ["HF_HUB_CACHE"] = str(models / ".hf-cache" / "hub")
    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.path.insert(0, str(tts_root / "Irodori-TTS"))

    with redirect_stdout(sys.stderr):
        from irodori_tts.inference_runtime import InferenceRuntime, RuntimeKey, SamplingRequest, save_wav

        references = [str(path) for path in IrodoriVoice.load_references(tts_root)]
        if not references:
            raise FileNotFoundError(f"参考音频清单为空：{manifest}")
    key = RuntimeKey(
        checkpoint=str(tts_root / MODEL_PATH),
        codec_repo=str(tts_root / CODEC_PATH),
        model_device="cuda:0",
        model_precision="bf16",
        codec_device="cuda:0",
        codec_precision="fp32",
    )

    runtime = None
    for line in sys.stdin:
        try:
            message = json.loads(line)
            output = Path(message["output"])
            with redirect_stdout(sys.stderr):
                if runtime is None:
                    runtime = InferenceRuntime.from_key(key)
                result = runtime.synthesize(SamplingRequest(text=message["text"], ref_wavs=references))
                peak = result.audio.abs().max().item()
                if not math.isfinite(peak) or peak <= 0:
                    raise ValueError("Irodori 生成了无效音频")
                audio = result.audio * min(1.0, 10 ** (-1 / 20) / peak)
                pending = output.with_suffix(".pending.wav")
                try:
                    save_wav(pending, audio, result.sample_rate)
                    pending.replace(output)
                finally:
                    pending.unlink(missing_ok=True)
            reply = {"sample_rate": result.sample_rate, "duration_ms": audio.shape[-1] * 1000 / result.sample_rate}
        except Exception as exc:
            traceback.print_exc()
            reply = {"error": str(exc)}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    worker(Path(sys.argv[1]))
