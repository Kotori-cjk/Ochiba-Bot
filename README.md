# Ochiba Bot

橘落叶桌面对话助手，灵感来自《星辰恋曲的白色永恒》。支持流式聊天、中日文回复切换、本地对话记忆，以及可选的日语语音。项目面向 Windows。

## 快速开始

准备 Git、64 位 Python 3.11 及支持流式 Chat Completions 的 API。以下 PowerShell 命令将两个仓库克隆到同一目录下。

```powershell
git clone https://github.com/Kotori-cjk/Ochiba-Bot.git
git clone https://github.com/KASA2AI/Spica-Chatbot_Release.git Spica
git -C Spica checkout 6e67342e402b0641b6d30f2a76290ab985738546
cd Ochiba-Bot
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r ..\Spica\requirements-windows-base.txt
Copy-Item .env.example .env
```

在 `.env` 中填写 `OPENAI_API_KEY` 和 `MODEL`。使用 OpenAI 兼容服务时，再设置 `OPENAI_BASE_URL`。环境变量优先于 `.env`。已有 Spica 安装时，可通过 `OCHIBA_SPICA_ROOT` 指向其源码目录，通过 `OCHIBA_PYTHON_DIR` 指向已有环境中 `python.exe` 所在目录。

```powershell
.\start_ochiba_ui.bat --no-voice
```

在「设置 → 对话与声音 → 回复文字」选择中文或日文，默认为日文。更改从下一条回复生效，重启后保留。语音始终朗读日语。外观设置可切换制服和振袖。

也可以用命令行聊天，输入 `/exit` 退出。

```powershell
.\start_ochiba.bat --text-only
.\start_ochiba.bat --text-only --text "おはよう。今日は何をしようか？"
```

## 日语语音

语音功能使用独立的 Irodori-TTS 环境。以下命令从上一步的 `Ochiba-Bot` 目录开始，需准备支持 CUDA 12.8 的 NVIDIA 环境和 [uv](https://docs.astral.sh/uv/)。

```powershell
New-Item -ItemType Directory ..\tts -Force | Out-Null
Push-Location ..\tts
git clone https://github.com/Aratako/Irodori-TTS.git
git -C Irodori-TTS checkout f01c08cd40c0afa62a862439a5de12f6dcf62054
uv sync --project Irodori-TTS --extra cu128
$hf = ".\Irodori-TTS\.venv\Scripts\hf.exe"
& $hf download Aratako/Irodori-TTS-v4.1-Small model.safetensors "tokenizer/*" --local-dir models/Irodori-TTS-v4.1-Small
& $hf download Aratako/Semantic-DACVAE-Japanese-32dim weights.pth --local-dir models/Semantic-DACVAE-Japanese-32dim
$env:HF_HUB_CACHE = Join-Path (Get-Location) "models\.hf-cache\hub"
& $hf download sony/silentcipher
Pop-Location
```

将已获配音者明确同意的日语参考 WAV 放在 `tts/voices/tachibana_ochiba/`。在同目录创建 UTF-8 的 `references.tsv`，首行为 `wav`，之后每行填写一个 WAV 文件的相对路径。仓库提供语音接口，参考录音由使用者自行准备。语音依赖缺失时，应用自动使用文字模式。已有语音环境时，可将 `OCHIBA_TTS_ROOT` 指向对应的 `tts` 目录。

```powershell
.\start_ochiba_ui.bat
.\start_ochiba.bat --text "今日もお疲れさま。" --no-play
```

`--no-warmup` 将语音模型的加载延迟到第一条回复。`--no-play` 在命令行生成 WAV 并打印路径。聊天记录、偏好、输出音频和日志保存在本地 `.local/`。文字请求和近期对话上下文会发送到配置的 API。

## 开发

修改 [角色卡](system_prompt.md) 后重启即可生效。在已创建的环境中运行测试。测试使用模拟的模型响应，不需要 API 密钥或 GPU。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

## 致谢与素材

聊天运行时来自 [Spica](https://github.com/KASA2AI/Spica-Chatbot_Release)，按 [Spica 源码许可证](https://github.com/KASA2AI/Spica-Chatbot_Release/blob/6e67342e402b0641b6d30f2a76290ab985738546/LICENSE) 单独安装和使用。语音依赖 [Irodori-TTS](https://github.com/Aratako/Irodori-TTS)、[v4.1 Small](https://huggingface.co/Aratako/Irodori-TTS-v4.1-Small) 和 [Semantic DACVAE](https://huggingface.co/Aratako/Semantic-DACVAE-Japanese-32dim)。

这是非官方同人项目。橘落叶、原作设定和立绘的权利归各自权利人所有。
