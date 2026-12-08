# =============================================================================
# 环境自检：两个后端跑本机，所以这里要校验 JDK / Python 的主版本。
# 用法: powershell -ExecutionPolicy Bypass -File scripts/env_check.ps1
# 通过后再 start-all.ps1 / smoke_test.ps1，避免"版本不对却一路报奇怪错误"。
# =============================================================================
$ErrorActionPreference = "Continue"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot

$fail = 0
function Ok($msg)   { Write-Host "  [OK]   $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "  [WARN] $msg" -ForegroundColor Yellow }
function Bad($msg)  { Write-Host "  [FAIL] $msg" -ForegroundColor Red; $script:fail++ }

function FirstLine([scriptblock]$cmd) {
    try { $out = & $cmd 2>&1 | Out-String; return ($out -split "`r?`n")[0].Trim() } catch { return $null }
}

Write-Host "`n== 1. 后端运行时（两个后端跑本机，这一节必须全绿）==" -ForegroundColor Cyan

# JDK 17
$javaCmd = Get-Command java -ErrorAction SilentlyContinue
if (-not $javaCmd) {
    Bad "未找到 java —— 需要 JDK 17（winget install -e --id EclipseAdoptium.Temurin.17.JDK）"
} else {
    $javaVer = FirstLine { java -version }
    if ($javaVer -match '"(\d+)\.') {
        $major = [int]$Matches[1]
        if ($major -eq 17) { Ok "java: $javaVer" } else { Bad "java 主版本为 $major，需要 17（不要用 21）" }
    } else { Warn "无法解析 java 版本：$javaVer" }
}

# Python 3.10（注意：Microsoft Store 的别名会假装存在但执行失败）
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Bad "未找到 python —— 需要 Python 3.10（winget install -e --id Python.Python.3.10）"
} else {
    $pyVer = FirstLine { python --version }
    if ($pyVer -match 'Python (\d+)\.(\d+)') {
        $pmaj = [int]$Matches[1]; $pmin = [int]$Matches[2]
        if ($pmaj -eq 3 -and $pmin -eq 10) { Ok "python: $pyVer" }
        else { Bad "python 为 $pmaj.$pmin，需要 3.10（rapidocr / pymupdf 在过新版本上 wheel 可能缺失）" }
    } else {
        Bad "python 不可用：$pyVer（若是 Microsoft Store 别名，请装官方 3.10 安装包）"
    }
}

# Maven
$mvn = Get-Command mvn -ErrorAction SilentlyContinue
if ($mvn) {
    $mvnVer = FirstLine { mvn -v }
    if ($mvnVer -match '(\d+)\.(\d+)') { Ok "maven: $mvnVer" } else { Warn "maven 版本未知：$mvnVer" }
} else {
    Bad "未找到 mvn —— 需要 Maven 3.9（winget install -e --id Apache.Maven）"
}

# Node 18
$node = Get-Command node -ErrorAction SilentlyContinue
if ($node) {
    $nv = (node -v) -replace '^v', ''
    $nmaj = [int]($nv.Split('.')[0])
    if ($nmaj -ge 18 -and $nmaj -le 20) { Ok "node: v$nv" }
    else { Bad "node 为 v$nv，需要 18（用 nvm use 18，见 web/.nvmrc）" }
} else { Bad "未找到 node —— 前端需要 Node 18" }

$pnpm = Get-Command pnpm -ErrorAction SilentlyContinue
if ($pnpm) { Ok "pnpm: $(pnpm -v)" } else { Warn "未找到 pnpm，可执行 corepack enable" }

Write-Host "`n== 2. Docker（只用来跑三个中间件）==" -ForegroundColor Cyan
if (Get-Command docker -ErrorAction SilentlyContinue) {
    try {
        $dv = docker version --format '{{.Server.Version}}' 2>$null
        if ($dv) { Ok "Docker 引擎可用: $dv" } else { Bad "Docker 引擎未就绪（启动 Docker Desktop 后重试）" }
    } catch { Bad "Docker 引擎不可用" }
    $cv = (docker compose version --short 2>$null)
    if ($cv) { Ok "docker compose: $cv" } else { Bad "docker compose 不可用" }
} else { Bad "未找到 docker —— MySQL/Redis/Qdrant 需要它" }

Write-Host "`n== 3. 配置文件 ==" -ForegroundColor Cyan
if (Test-Path ".env") { Ok ".env 存在" }
elseif (Test-Path ".env.example") { Warn ".env 不存在，将使用默认值；建议 Copy-Item .env.example .env" }
else { Bad ".env.example 缺失" }

Write-Host "`n== 4. 端口占用 ==" -ForegroundColor Cyan
$ports = [ordered]@{
    3306 = "MySQL (MYSQL_HOST_PORT)"
    6379 = "Redis (REDIS_HOST_PORT)"
    6333 = "Qdrant (QDRANT_HTTP_PORT)"
    8000 = "ai-service（本机 uvicorn）"
    8080 = "backend（本机 mvn spring-boot:run）"
    5173 = "web（pnpm dev）"
}
foreach ($entry in $ports.GetEnumerator()) {
    $inUse = $null -ne (Get-NetTCPConnection -LocalPort $entry.Key -State Listen -ErrorAction SilentlyContinue)
    if ($inUse) { Warn "端口 $($entry.Key) 被占用 —— $($entry.Value)" } else { Ok "端口 $($entry.Key) 空闲 —— $($entry.Value)" }
}

Write-Host "`n== 5. 数据卷残留 ==" -ForegroundColor Cyan
$vols = docker volume ls --format '{{.Name}}' 2>$null | Where-Object { $_ -like 'ai-interviewer-*' }
if ($vols) { Warn "已存在卷：$($vols -join ', ')；要验证可复现请先 down -v" } else { Ok "无残留数据卷" }

Write-Host ""
if ($fail -gt 0) {
    Write-Host "自检未通过：$fail 项失败。按上方 [FAIL] 处理后再启动。" -ForegroundColor Red
    exit 1
}
Write-Host "自检通过。下一步：docker compose -f docker/docker-compose.yml up -d，然后起两个后端与前端。" -ForegroundColor Green
exit 0
