param(
    [switch]$WithVoice,
    [switch]$NonInteractive,
    [string]$SpicaDir = "",
    [string]$TtsDir = "",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

foreach ($arg in ($ExtraArgs | Where-Object { $_ })) {
    switch -Regex ($arg) {
        '^(--with-voice|-WithVoice)$' { $WithVoice = $true }
        '^(--non-interactive|--yes|-y)$' { $NonInteractive = $true }
        '^(-h|--help|/\?)$' {
            Write-Host "用法: .\setup.bat [--with-voice] [--non-interactive]"
            exit 0
        }
        default {
            Write-Warning "忽略未知参数: $arg"
        }
    }
}

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ParentDir = Split-Path -Parent $RepoRoot
$PinnedSpicaCommit = "6e67342e402b0641b6d30f2a76290ab985738546"
$SpicaUrl = "https://github.com/KASA2AI/Spica-Chatbot_Release.git"
$PinnedIrodoriCommit = "f01c08cd40c0afa62a862439a5de12f6dcf62054"
$IrodoriUrl = "https://github.com/Aratako/Irodori-TTS.git"
$Utf8NoBom = [System.Text.UTF8Encoding]::new($false)

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Fail-Install([string]$Message) {
    Write-Host ""
    Write-Host "[ERROR] $Message" -ForegroundColor Red
    exit 1
}

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

# The pinned Spica runtime cannot validate .env metadata on Windows with Python 3.13+.
$PythonCheck = "import struct, sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] < (3, 13) and struct.calcsize('P') == 8 else 1)"

function Resolve-HostPython {
    if ($env:OCHIBA_PYTHON_DIR) {
        $cand = Join-Path $env:OCHIBA_PYTHON_DIR "python.exe"
        if (Test-Path $cand) {
            return @($cand)
        }
    }

    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        if (Test-Command "py") {
            $null = & py -3.11 -c $PythonCheck 2>$null
            if ($LASTEXITCODE -eq 0) {
                return @("py", "-3.11")
            }
        }

        foreach ($cmd in @("python", "python3")) {
            if (Test-Command $cmd) {
                $null = & $cmd -c $PythonCheck 2>$null
                if ($LASTEXITCODE -eq 0) {
                    return @($cmd)
                }
            }
        }
    } finally {
        $ErrorActionPreference = $prevPref
    }

    Fail-Install "未找到兼容的 64 位 Python (3.10–3.12，推荐 Python 3.11)。请先安装 Python 3.11 (https://www.python.org/downloads/windows/) 并勾选 Add Python to PATH，然后重新运行 setup.bat。"
}

function Invoke-Py([string[]]$Prefix, [string[]]$PyArgs) {
    $exe = $Prefix[0]
    $base = @()
    if ($Prefix.Length -gt 1) {
        $base = $Prefix[1..($Prefix.Length - 1)]
    }
    & $exe @($base + $PyArgs)
    if ($LASTEXITCODE -ne 0) {
        Fail-Install "Python 命令执行失败 ($exe $($PyArgs -join ' '))"
    }
}

Write-Host "=========================================" -ForegroundColor Magenta
Write-Host "   Ochiba Bot (橘落叶) Windows 部署向导" -ForegroundColor Magenta
Write-Host "=========================================" -ForegroundColor Magenta

if (-not (Test-Command "git")) {
    Fail-Install "未检测到 Git。请先安装 Git for Windows (https://git-scm.com/download/win) 后重试。"
}

$HostPython = Resolve-HostPython
Write-Host "使用 Python: $($HostPython -join ' ')"

# 1. Spica runtime dependency
Write-Step "1/4 检查并准备 Spica 运行时"
if ($SpicaDir) {
    $ResolvedSpica = $SpicaDir
} elseif ($env:OCHIBA_SPICA_ROOT) {
    $ResolvedSpica = $env:OCHIBA_SPICA_ROOT
} else {
    $ResolvedSpica = Join-Path $ParentDir "Spica"
}

if (Test-Path (Join-Path $ResolvedSpica "spica")) {
    Write-Host "已存在 Spica 目录，跳过克隆: $ResolvedSpica"
} else {
    if ((Test-Path $ResolvedSpica) -and ((Get-ChildItem -Force $ResolvedSpica | Measure-Object).Count -gt 0)) {
        Fail-Install "目标 Spica 目录非空且缺少 spica 模块: $ResolvedSpica"
    }
    Write-Host "正在克隆 Spica 运行时到 $ResolvedSpica ..."
    git clone $SpicaUrl $ResolvedSpica
    if ($LASTEXITCODE -ne 0) {
        Fail-Install "克隆 Spica 失败，请检查网络或手动克隆后重试。"
    }
    git -C $ResolvedSpica checkout $PinnedSpicaCommit
    if ($LASTEXITCODE -ne 0) {
        Fail-Install "检出 Spica 兼容版本 ($PinnedSpicaCommit) 失败。"
    }
}

# 2. Virtualenv + lightweight dependencies
Write-Step "2/4 创建环境并安装轻量依赖"
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if ($env:OCHIBA_PYTHON_DIR -and (Test-Path (Join-Path $env:OCHIBA_PYTHON_DIR "python.exe"))) {
    $TargetPython = Join-Path $env:OCHIBA_PYTHON_DIR "python.exe"
    Write-Host "检测到 OCHIBA_PYTHON_DIR，将安装依赖到现有环境: $TargetPython"
} else {
    if (-not (Test-Path $VenvPython)) {
        Write-Host "正在创建虚拟环境: $VenvDir"
        Invoke-Py $HostPython @("-m", "venv", $VenvDir)
    }
    $TargetPython = $VenvPython
}

& $TargetPython -c $PythonCheck
if ($LASTEXITCODE -ne 0) {
    Fail-Install "现有 Python 环境不兼容，请改用 64 位 Python 3.11。若使用项目 .venv，请先备份该目录，再重新运行 setup.bat。"
}

& $TargetPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    Write-Warning "pip 自更新未成功，将继续安装依赖..."
}
& $TargetPython -m pip install -r (Join-Path $RepoRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Fail-Install "依赖安装失败。若国内网络下载慢，可先配置 pip 镜像后再重新运行 setup.bat。"
}

& $TargetPython -c "import PySide6, openai, httpx, pydantic, yaml, dotenv, numpy"
if ($LASTEXITCODE -ne 0) {
    Fail-Install "依赖导入校验未通过，请检查上方 pip 输出。"
}
Write-Host "核心依赖校验通过。"

# 3. Configure .env
Write-Step "3/4 配置模型与 API (.env)"
$EnvPath = Join-Path $RepoRoot ".env"
$EnvExamplePath = Join-Path $RepoRoot ".env.example"
if (-not (Test-Path $EnvPath)) {
    Copy-Item $EnvExamplePath $EnvPath
    Write-Host "已生成 .env 配置文件。"
}

$EnvRaw = [System.IO.File]::ReadAllText($EnvPath, $Utf8NoBom)
$HasKey = $EnvRaw -match '(?m)^OPENAI_API_KEY=\S+'
if (-not $HasKey -and -not $NonInteractive) {
    Write-Host ""
    Write-Host "当前 .env 尚未设置 OPENAI_API_KEY（纯测试/预览立绘可直接回车跳过，稍后编辑 .env）。"
    $ProviderChoice = Read-Host "选择预设服务商: [1] DeepSeek  [2] OpenAI 官方  [3] 自定义 OpenAI 兼容服务  [直接回车跳过]"
    if ($ProviderChoice -in @("1", "2", "3")) {
        $BaseUrl = ""
        $ModelName = "gpt-4.1-mini"
        if ($ProviderChoice -eq "1") {
            $BaseUrl = "https://api.deepseek.com"
            $ModelName = "deepseek-chat"
        } elseif ($ProviderChoice -eq "3") {
            $BaseUrl = (Read-Host "请输入 OPENAI_BASE_URL (例如 https://api.deepseek.com/v1)").Trim()
            $ModelInput = (Read-Host "请输入 MODEL 名称 (默认 gpt-4.1-mini)").Trim()
            if ($ModelInput) { $ModelName = $ModelInput }
        } else {
            $ModelInput = (Read-Host "请输入 MODEL 名称 (默认 gpt-4.1-mini)").Trim()
            if ($ModelInput) { $ModelName = $ModelInput }
        }
        $ApiKeyInput = (Read-Host "请输入 API Key (留空则暂不写入)").Trim()
        $NewEnv = @(
            "OPENAI_API_KEY=$ApiKeyInput"
            "OPENAI_BASE_URL=$BaseUrl"
            "MODEL=$ModelName"
        ) -join [Environment]::NewLine
        [System.IO.File]::WriteAllText($EnvPath, $NewEnv + [Environment]::NewLine, $Utf8NoBom)
        Write-Host "已写入 .env 配置。"
    }
}

# 4. Optional Irodori-TTS deployment
$ShouldInstallVoice = [bool]$WithVoice
if (-not $ShouldInstallVoice -and -not $NonInteractive) {
    Write-Host ""
    $VoiceReply = Read-Host "是否一并部署可选日语语音引擎 Irodori-TTS？(需 NVIDIA GPU/CUDA 12.8 与 uv) [y/N]"
    if ($VoiceReply -match '^(y|yes)$') {
        $ShouldInstallVoice = $true
    }
}

Write-Step "4/4 语音环境与完成检查"
if ($ShouldInstallVoice) {
    if (-not (Test-Command "uv")) {
        Fail-Install "部署语音引擎需要 uv。请先执行 'winget install --id=astral-sh.uv -e' 或参考 https://docs.astral.sh/uv/ 安装后，运行 '.\setup.bat --with-voice'。"
    }
    $ResolvedTts = if ($TtsDir) { $TtsDir } elseif ($env:OCHIBA_TTS_ROOT) { $env:OCHIBA_TTS_ROOT } else { Join-Path $ParentDir "tts" }
    New-Item -ItemType Directory -Path $ResolvedTts -Force | Out-Null

    $IrodoriDir = Join-Path $ResolvedTts "Irodori-TTS"
    if (-not (Test-Path $IrodoriDir)) {
        git clone $IrodoriUrl $IrodoriDir
        if ($LASTEXITCODE -ne 0) { Fail-Install "克隆 Irodori-TTS 失败。" }
        git -C $IrodoriDir checkout $PinnedIrodoriCommit
        if ($LASTEXITCODE -ne 0) { Fail-Install "检出 Irodori-TTS 指定版本失败。" }
    } else {
        Write-Host "已存在 Irodori-TTS，跳过克隆: $IrodoriDir"
    }

    Push-Location $ResolvedTts
    try {
        uv sync --project Irodori-TTS --extra cu128
        if ($LASTEXITCODE -ne 0) { Fail-Install "uv sync 安装 Irodori-TTS 失败。" }
        $HfExe = Join-Path $IrodoriDir ".venv\Scripts\hf.exe"
        if (-not (Test-Path $HfExe)) { Fail-Install "未找到 $HfExe" }

        & $HfExe download Aratako/Irodori-TTS-v4.1-Small model.safetensors "tokenizer/*" --local-dir models/Irodori-TTS-v4.1-Small
        if ($LASTEXITCODE -ne 0) { Fail-Install "下载 Irodori-TTS-v4.1-Small 失败。若无法直连 HuggingFace，可先设置 `$env:HF_ENDPOINT='https://hf-mirror.com'。" }
        & $HfExe download Aratako/Semantic-DACVAE-Japanese-32dim weights.pth --local-dir models/Semantic-DACVAE-Japanese-32dim
        if ($LASTEXITCODE -ne 0) { Fail-Install "下载 Semantic-DACVAE-Japanese-32dim 失败。" }
        $env:HF_HUB_CACHE = Join-Path $ResolvedTts "models\.hf-cache\hub"
        & $HfExe download sony/silentcipher
        if ($LASTEXITCODE -ne 0) { Fail-Install "下载 sony/silentcipher 失败。" }

        $VoiceRefDir = Join-Path $ResolvedTts "voices\tachibana_ochiba"
        New-Item -ItemType Directory -Path $VoiceRefDir -Force | Out-Null
        $RefTsv = Join-Path $VoiceRefDir "references.tsv"
        $BundledRefTsv = Join-Path $RepoRoot "voices\tachibana_ochiba\references.tsv"
        if (-not (Test-Path $RefTsv) -and (Test-Path $BundledRefTsv -PathType Leaf)) {
            Write-Host "将使用仓库中的参考音频清单: $BundledRefTsv"
        } elseif (-not (Test-Path $RefTsv)) {
            [System.IO.File]::WriteAllText($RefTsv, "wav`n", $Utf8NoBom)
            Write-Host "已创建参考音频清单模板: $RefTsv" -ForegroundColor Yellow
            Write-Host "请将已获授权的参考 WAV 放到 $VoiceRefDir 并在 references.tsv 的 wav 列下逐行填写相对路径。" -ForegroundColor Yellow
        }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "已跳过语音引擎部署（可随时运行 .\setup.bat --with-voice 补充安装）。无语音依赖时窗口会自动以纯文字模式启动。"
}

Write-Host ""
Write-Host "部署完成！现在可以：" -ForegroundColor Green
Write-Host "  - 双击 start_ochiba_ui.bat 启动桌面立绘聊天窗口" -ForegroundColor Green
Write-Host "  - 或运行 .\start_ochiba.bat --text-only 使用命令行聊天" -ForegroundColor Green
