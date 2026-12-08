# =============================================================================
# 全链自检（L2 判据）。退出码 0 才算通过。
# 与 docs/03 §3.3 的判定矩阵一一对应，顺序也一致——失败时能直接定位到哪一环。
# 用法: powershell -ExecutionPolicy Bypass -File scripts/smoke_test.ps1
# =============================================================================
$ErrorActionPreference = "Continue"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot

$compose = "docker/docker-compose.yml"
$mysqlContainer = "ai-interviewer-mysql"
$redisContainer = "ai-interviewer-redis"

function Env([string]$name, [string]$default) {
    $v = [Environment]::GetEnvironmentVariable($name)
    if ([string]::IsNullOrWhiteSpace($v)) { return $default }
    return $v
}
$aiPort = Env "AI_SERVICE_PORT" "8000"
$bePort = Env "BACKEND_PORT" "8080"
$webPort = Env "WEB_PORT" "5173"
$qPort = Env "QDRANT_HTTP_PORT" "6333"

$script:results = @()
function Check([string]$name, [scriptblock]$body) {
    try {
        $detail = & $body
        $script:results += [pscustomobject]@{ Name = $name; Status = "OK"; Detail = $detail }
        Write-Host ("  [{0}] {1,-12} OK    {2}" -f $script:results.Count, $name, $detail) -ForegroundColor Green
    } catch {
        $script:results += [pscustomobject]@{ Name = $name; Status = "FAIL"; Detail = $_.Exception.Message }
        Write-Host ("  [{0}] {1,-12} FAIL  {2}" -f $script:results.Count, $name, $_.Exception.Message) -ForegroundColor Red
    }
}
function Skip([string]$name, [string]$reason) {
    $script:results += [pscustomobject]@{ Name = $name; Status = "SKIP"; Detail = $reason }
    Write-Host ("  [{0}] {1,-12} SKIP  {2}" -f $script:results.Count, $name, $reason) -ForegroundColor DarkGray
}

Write-Host "`n全链自检开始（判据见 docs/03 §3.3）`n" -ForegroundColor Cyan
$swTotal = [System.Diagnostics.Stopwatch]::StartNew()

# ------------------------------------------------ 1 MySQL
Check "MySQL" {
    $out = docker exec $mysqlContainer sh -c 'mysqladmin ping -h 127.0.0.1 -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" --silent' 2>&1
    if ($LASTEXITCODE -ne 0 -or "$out" -notmatch "mysqld is alive") { throw "mysqladmin ping 未返回 alive" }
    "mysqld is alive"
}

# ------------------------------------------------ 2 Redis
Check "Redis" {
    $out = docker exec $redisContainer redis-cli ping 2>&1
    if ("$out".Trim() -ne "PONG") { throw "PING 未返回 PONG: $out" }
    "PONG"
}

# ------------------------------------------------ 3 Qdrant
Check "Qdrant" {
    $r = Invoke-RestMethod -Uri "http://localhost:$qPort/collections" -TimeoutSec 5
    "collections: $($r.result.collections.Count)"
}

# ------------------------------------------------ 4 ai-service
Check "ai-service" {
    $h = Invoke-RestMethod -Uri "http://localhost:$aiPort/health" -TimeoutSec 10
    if ($h.status -ne "ok") { throw "status=$($h.status)" }
    $qdrant = $h.deps.qdrant
    "status=ok llm=$($h.llm) qdrant=$qdrant"
}

# ------------------------------------------------ 5 backend + 表结构
Check "backend" {
    $h = Invoke-RestMethod -Uri "http://localhost:$bePort/actuator/health" -TimeoutSec 15
    if ($h.status -ne "UP") { throw "status=$($h.status)" }

    $sql = "select count(*) as c from information_schema.tables where table_schema='$((Env 'MYSQL_DATABASE' 'interview'))'"
    $cnt = docker exec $mysqlContainer sh -c "mysql -u`"`$MYSQL_USER`" -p`"`$MYSQL_PASSWORD`" -N -B -e `"$sql`"" 2>&1
    $tables = [int]("$cnt".Trim().Split("`n")[0])
    # 17 张业务表 + flyway_schema_history
    if ($tables -lt 18) { throw "表数量 $tables < 18，Flyway 未完成迁移" }
    "status=UP tables=$tables"
}

# ------------------------------------------------ 6 web
Check "web" {
    $r = Invoke-WebRequest -Uri "http://localhost:$webPort" -TimeoutSec 5 -UseBasicParsing
    if ($r.StatusCode -ne 200) { throw "HTTP $($r.StatusCode)" }
    "http 200 (宿主机 $webPort)"
}

# ------------------------------------------------ 7 全链流式
Check "全链" {
    $url = "http://localhost:$bePort/api/v1/test/stream"
    $payload = '{"text":"请用一句话说明你是来做什么的"}'
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $client = [System.Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(60)

    $req = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Post, $url)
    $req.Content = [System.Net.Http.StringContent]::new($payload, [System.Text.Encoding]::UTF8, "application/json")
    $req.Headers.Accept.ParseAdd("text/event-stream")

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $resp = $client.SendAsync($req, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
    if (-not $resp.IsSuccessStatusCode) { throw "HTTP $([int]$resp.StatusCode)" }

    $stream = $resp.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
    $reader = [System.IO.StreamReader]::new($stream)
    $firstMs = $null; $tokens = 0; $done = $false; $degraded = $false

    while ($true) {
        $line = $reader.ReadLine()
        if ($null -eq $line) { break }
        if ($line.StartsWith("event: token")) {
            if ($null -eq $firstMs) { $firstMs = $sw.ElapsedMilliseconds }
            $tokens++
        } elseif ($line.StartsWith("event: degraded")) {
            $degraded = $true
        } elseif ($line.StartsWith("event: done")) {
            $done = $true
            break
        }
        if ($sw.ElapsedMilliseconds -gt 45000) { break }
    }
    $reader.Dispose(); $stream.Dispose(); $client.Dispose()

    if ($tokens -eq 0) { throw "没有收到任何 token（SSE 被缓冲或链路断开）" }
    if (-not $done) { throw "未收到 done 事件（流未正常收尾）" }
    if ($degraded) { throw "收到 degraded 事件：模型不可用，链路虽通但未拿到真实输出" }
    "firstToken=${firstMs}ms tokens=$tokens"
}

# ------------------------------------------------ 汇总
$swTotal.Stop()
Write-Host ""
$fail = @($script:results | Where-Object { $_.Status -eq "FAIL" })
$skip = @($script:results | Where-Object { $_.Status -eq "SKIP" })

if ($fail.Count -gt 0) {
    Write-Host "自检失败：$($fail.Count) 项未通过 -> $($fail.Name -join ', ')" -ForegroundColor Red
    Write-Host "排查顺序：docker compose ps -> logs --tail=80 <服务> -> 本脚本重跑" -ForegroundColor Yellow
    exit 1
}
if ($skip.Count -gt 0) {
    Write-Host "自检通过（$($skip.Count) 项跳过：$($skip.Name -join ', ')），耗时 $($swTotal.ElapsedMilliseconds)ms" -ForegroundColor Yellow
    exit 0
}
Write-Host "ALL GREEN —— 耗时 $($swTotal.ElapsedMilliseconds)ms" -ForegroundColor Green
exit 0
