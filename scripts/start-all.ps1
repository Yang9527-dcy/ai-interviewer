# =============================================================================
# 一键拉起中间件，并提示两个后端的启动命令。
#
#   powershell -ExecutionPolicy Bypass -File scripts/start-all.ps1                  # 起三个中间件 + 提示后端命令 + 起前端
#   powershell -ExecutionPolicy Bypass -File scripts/start-all.ps1 -NoFrontend      # 只起中间件，其余自己来
#
# 两个后端跑本机（不进容器），所以这个脚本**不替你启动后端**——
# 它们需要在你自己的终端/IDE 里跑，才能有断点与热重载。
# 起完后另开两个终端执行脚本打印出的两条命令，再跑 scripts/smoke_test.ps1。
# =============================================================================
param(
    [switch]$NoFrontend
)

$ErrorActionPreference = "Stop"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot
$compose = "docker/docker-compose.yml"

function Fail($msg, $service) {
    Write-Host "`n[FAIL] $msg" -ForegroundColor Red
    if ($service) {
        Write-Host "------ $service 最后 40 行日志 ------" -ForegroundColor Yellow
        docker compose -f $compose logs --tail=40 $service
    }
    exit 1
}

Write-Host "==> 1/3 拉起三个中间件" -ForegroundColor Cyan
docker compose -f $compose up -d
if ($LASTEXITCODE -ne 0) { Fail "compose up 失败" $null }

Write-Host "==> 2/3 等待 healthy（最多 120 秒）" -ForegroundColor Cyan
$services = @("mysql", "redis", "qdrant")
$deadline = (Get-Date).AddSeconds(120)
$bad = @()
while ((Get-Date) -lt $deadline) {
    $lines = docker compose -f $compose ps --format "{{.Service}}|{{.State}}" 2>$null
    $states = @{}
    foreach ($line in $lines) {
        $parts = "$line".Split("|")
        if ($parts.Count -eq 2) { $states[$parts[0]] = $parts[1] }
    }
    $bad = @()
    foreach ($s in $services) {
        if (-not $states.ContainsKey($s)) { $bad += "$s(缺失)"; continue }
        if ($states[$s] -notin @("running", "healthy")) { $bad += "$s($($states[$s]))" }
    }
    if ($bad.Count -eq 0) { Write-Host "    就绪: $($services -join ', ')" -ForegroundColor Green; break }
    Start-Sleep -Seconds 2
}
if ($bad.Count -gt 0) { Fail "以下中间件未就绪: $($bad -join ', ')" ($bad[0].Split("(")[0]) }

Write-Host "==> 3/3 接下来需要你手动起这两条（另开两个终端）" -ForegroundColor Yellow
Write-Host ""
Write-Host "    # 模型服务" -ForegroundColor Gray
Write-Host "    cd ai-service" -ForegroundColor Gray
Write-Host "    python -m venv .venv; .\.venv\Scripts\Activate.ps1" -ForegroundColor Gray
Write-Host "    pip install -r requirements.txt" -ForegroundColor Gray
Write-Host "    uvicorn app.main:app --reload --port 8000" -ForegroundColor Gray
Write-Host ""
Write-Host "    # 业务服务（Flyway 会自动建 17 张表）" -ForegroundColor Gray
Write-Host "    cd backend" -ForegroundColor Gray
Write-Host "    mvn spring-boot:run" -ForegroundColor Gray
Write-Host ""
Write-Host "    未配置 LLM_PRIMARY_API_KEY 时会自动进入 Mock 模式，不需要任何 Key。" -ForegroundColor Gray

if (-not $NoFrontend) {
    $webDir = Join-Path $repoRoot "web"
    if (Test-Path (Join-Path $webDir "node_modules")) {
        $webLog = Join-Path $repoRoot "logs/web-dev.log"
        New-Item -ItemType Directory -Force -Path (Split-Path $webLog) | Out-Null
        Start-Process -FilePath "pnpm" -ArgumentList "dev" -WorkingDirectory $webDir `
            -RedirectStandardOutput $webLog -RedirectStandardError "$webLog.err" -WindowStyle Hidden
        Write-Host "`n    前端已在后台启动：logs/web-dev.log （http://localhost:5173）" -ForegroundColor Green
    } else {
        Write-Host "`n    前端依赖未安装，先执行：cd web; pnpm install; pnpm dev" -ForegroundColor Yellow
    }
}

Write-Host "`n全部就绪后运行：powershell -ExecutionPolicy Bypass -File scripts/smoke_test.ps1" -ForegroundColor Green
exit 0
