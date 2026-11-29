# Ochiba Bot（橘落叶）

![橘落叶](assets/ochiba_banner.jpg)

来自《星辰恋曲的白色永恒》的 **橘落叶（Tachibana Ochiba）** Windows 桌面透明伴侣。复用 [Spica](https://github.com/KASA2AI/Spica-Chatbot_Release) 的桌面渲染与对话引擎，支持流式聊天、中文/日文显示切换、服装与立绘朝向切换、本地长短期记忆，以及可选的日语原声语音合成（[Irodori-TTS](https://github.com/Aratako/Irodori-TTS)）。

---

## 一键部署（推荐）

提前安装 **Git for Windows** 与 **64 位 Python 3.10–3.12（推荐 Python 3.11；暂不支持 3.13+，安装时请勾选 `Add Python to PATH`）**，然后执行：

```powershell
git clone https://github.com/Kotori-cjk/Ochiba-Bot.git
cd Ochiba-Bot
.\setup.bat
```

或在下载解压仓库后直接 **双击 `setup.bat`**。脚本会自动完成：
1. 自动克隆并检出兼容版本的 `Spica` 运行时到同级目录 `..\Spica`；
2. 创建独立虚拟环境 `.venv`，仅安装 [requirements.txt](requirements.txt) 所需的轻量依赖（7 个基础包，无需安装 PyAudio / Faster-Whisper / OCR 等重型组件）；
3. 生成 `.env` 并引导配置模型 API（支持 OpenAI、DeepSeek 及兼容接口）；
4. 可选提示是否继续部署日语语音引擎（或随时执行 `.\setup.bat --with-voice` 补充安装）。

部署完成后，直接双击 **`start_ochiba_ui.bat`** 启动桌面伴侣窗口（首次未配置语音、或参考音频与模型不可用时自动以纯文字模式启动）：

```powershell
.\start_ochiba_ui.bat
```

---

## 日常使用与功能说明

- **移动与缩放**：按住人物立绘或对话框任意区域拖拽移动窗口；拖动右下角缩放柄调整窗口大小。
- 在右上角 `⚙︎` 的「外观与缩放」里可选制服、振袖、睡衣、围巾便服或无围巾便服。「立绘朝向」可在正面和侧面之间即时切换，两项偏好都会保存。振袖的正面沿用原来的近正面站姿。
- **中文 / 日文显示切换**：在右上角 `⚙︎` 的「回复文字」设置中切换 **中文** 或 **日文**。默认显示日文，设置从下一条回复起生效，语音始终使用日语。
- **对话历史与打断**：点击对话框右侧折叠按钮（`…`）展开或收起完整聊天记录；落叶发言期间点击「停止」可随时打断输出与语音。
- **纯文字模式 / 命令行模式**：

```powershell
.\start_ochiba_ui.bat --no-voice
.\start_ochiba.bat --text-only
.\start_ochiba.bat --text-only --text "おはよう。今日は何をしようか？"
```

---

## 手动部署与 API 配置

如果你希望手动控制每一步，或已有现成环境（需 **64 位 Python 3.10–3.12**，推荐 3.11；因固定版本的 Spica 在 Windows + Python 3.13+ 下无法通过环境配置校验，暂不支持 3.13+）：

```powershell
git clone https://github.com/Kotori-cjk/Ochiba-Bot.git
git clone https://github.com/KASA2AI/Spica-Chatbot_Release.git Spica
git -C Spica checkout 6e67342e402b0641b6d30f2a76290ab985738546
cd Ochiba-Bot
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

编辑 `.env`（系统环境变量优先级高于 `.env`）：

```ini
# 示例 A：OpenAI 官方
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=
MODEL=gpt-4.1-mini

# 示例 B：DeepSeek（或任意 OpenAI 兼容端点）
# OPENAI_API_KEY=sk-...
# OPENAI_BASE_URL=https://api.deepseek.com
# MODEL=deepseek-chat
```

已有外部 Spica 或 Python 环境时，也可通过环境变量指定位置：
- `OCHIBA_SPICA_ROOT`：指向已有 Spica 源码根目录
- `OCHIBA_PYTHON_DIR`：指向已有环境中 `python.exe` / `pythonw.exe` 所在目录
- `OCHIBA_TTS_ROOT`：指向已有语音目录（默认同级 `..\tts`）

---

## 可选：日语语音（Irodori-TTS）

需要支持 CUDA 12.8 的 NVIDIA 显卡与 [uv](https://docs.astral.sh/uv/)（若模型下载受限，可先设置 `$env:HF_ENDPOINT = "https://hf-mirror.com"`）。

### 自动安装语音环境

```powershell
.\setup.bat --with-voice
```

### 手动安装参考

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

### 参考音频与自定义清单

- **开箱即用的内置语音素材**：仓库已在 [voices/tachibana_ochiba/](voices/tachibana_ochiba/) 内置 **25 段**橘落叶日语原声 `.wav`（总长约 133 秒，约 12.1 MiB，涵盖 `main` 23 段与 `finale` 2 段），索引表位于 [catalog.tsv](voices/tachibana_ochiba/catalog.tsv)。默认合成清单 [references.tsv](voices/tachibana_ochiba/references.tsv) 已预先选取其中 5 段参考音频；使用 `.\setup.bat --with-voice` 完成模型部署后即可直接启用语音，不再需要手动生成空白清单。
- **自定义与覆盖（外部清单优先）**：如希望替换为其他**已获配音者明确同意**的日语参考 `.wav`，可在 `..\tts\voices\tachibana_ochiba\`（或 `%OCHIBA_TTS_ROOT%\voices\tachibana_ochiba\`）放置音频并编写 UTF-8 编码、制表符分隔的 `references.tsv`（需包含 `wav` 表头列）：

```tsv
wav
refs/sample_01.wav
refs/sample_02.wav
```

> 注意：只要外部 `..\tts\voices\tachibana_ochiba\references.tsv` 存在，就会覆盖仓库内置清单（包括早期安装脚本生成过的空模板）。如从旧版升级后仍处于纯文字模式，请检查并删除该外部空 `references.tsv`；此外，当参考音频、模型缺失或清单文件无法按 UTF-8 / TSV 解析时，程序会记录警告并自动以纯文字模式启动。

启动语音模式或测试语音合成：

```powershell
.\start_ochiba_ui.bat
.\start_ochiba.bat --text "今日もお疲れさま。" --no-play
```

- `--no-warmup`：延迟到第一条回复时再加载 TTS 模型
- `--no-play`：命令行生成 WAV 并输出音频文件路径

---

## 本地数据与隐私说明

- 所有对话记忆数据库、窗口偏好、生成音频与运行日志均保存在本地 `.local/` 目录（已被 `.gitignore` 忽略）：
  - 桌面端启动与无控制台 stderr 日志记录在 `.local/overlay.log`，启动异常时还会弹出错误提示框；
  - 语音子进程日志记录在 `.local/irodori.log`。
- 对话时，你输入的文本及近期上下文会发送到你在 `.env` / 环境变量中配置的 LLM API。

---

## 开发与测试

- 角色人设位于 [system_prompt.md](system_prompt.md)，修改后重启即可生效；立绘配置位于 [visual.yaml](visual.yaml) 与 [visual_rules.json](visual_rules.json)。
- 以下命令运行全部 10 项单元测试，覆盖环境配置、参考音频清单及回退、服装与朝向偏好、中/日显示与流式对话、预热期间关闭窗口和角色卡上下文。测试使用模拟响应与离屏 Qt，无需 API 密钥或 GPU。

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -v
```

---

## 致谢与声明

- 对话与桌面覆盖层底座来自 [Spica](https://github.com/KASA2AI/Spica-Chatbot_Release)（按 [Spica 源码许可证](https://github.com/KASA2AI/Spica-Chatbot_Release/blob/6e67342e402b0641b6d30f2a76290ab985738546/LICENSE) 独立安装与使用）。
- 日语零样本语音能力依赖 [Irodori-TTS](https://github.com/Aratako/Irodori-TTS)、[Irodori-TTS v4.1 Small](https://huggingface.co/Aratako/Irodori-TTS-v4.1-Small) 与 [Semantic DACVAE](https://huggingface.co/Aratako/Semantic-DACVAE-Japanese-32dim)。
- 制服、睡衣和便服的正面与侧面取自 [FAVORITE 官方 PC 试玩版](https://www.favo-soft.jp/soft/product/WhiteEternity/down.html#prologue_trial) 的 `graph_bs.bin`。振袖侧面来自 [社区解包展示](https://www.bilibili.com/opus/1138143333923684356)。
- 本项目为非官方同人开源项目；橘落叶角色设定、原画立绘及内置语音参考素材版权归各自权利人所有，仅供学习研究与个人同人交流，请在合法合规与尊重原作者权益的前提下使用，严禁用于商业用途或未获授权的侵权场景。
