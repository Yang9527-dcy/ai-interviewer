# =============================================================================
# 首 token 时延基线采集（T1-20 / PRD §9.3）
#
#   powershell -ExecutionPolicy Bypass -File scripts/latency_probe.ps1                       # 默认 100 次
#   powershell -ExecutionPolicy Bypass -File scripts/latency_probe.ps1 -Count 20 -Label steady
#
# 输出：控制台汇总 + dataset/bench/latency-<时间>.csv（每次一条记录）
# 说明：区分「首次调用（含建连）」与「稳态」，并记录调用时段——云端模型高峰期
#       时延差异本身就是论文里一张有价值的图。
# =============================================================================
param(
    [int]$Count = 100,
    [string]$BackendBase = "http://localhost:8080",
    [string]$Text = "请用一句话介绍你自己",
    [int]$TimeoutSeconds = 60,
    [string]$Label = "baseline"
)

$ErrorActionPreference = "Stop"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$outDir = Join-Path $repoRoot "dataset/bench"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$csvPath = Join-Path $outDir "latency-$stamp.csv"
"index,firstTokenMs,totalMs,tokens,startedAt,session" | Set-Content -Path $csvPath -Encoding UTF8

$url = "$BackendBase/api/v1/test/stream"
$payload = '{"text":"' + $Text + '"}'
$rows = @()

Write-Host "开始采集：$Count 次，目标 $url，时段 $(Get-Date -Format 'HH:mm')" -ForegroundColor Cyan

for ($i = 1; $i -le $Count; $i++) {
    $client = [System.Net.Http.HttpClient]::new()
    $client.Timeout = [TimeSpan]::FromSeconds($TimeoutSeconds)
    try {
        $req = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Post, $url)
        $req.Content = [System.Net.Http.StringContent]::new($payload, [System.Text.Encoding]::UTF8, "application/json")
        $req.Headers.Accept.ParseAdd("text/event-stream")

        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $startedAt = (Get-Date).ToString("o")
        $resp = $client.SendAsync($req, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
        if (-not $resp.IsSuccessStatusCode) { throw "HTTP $([int]$resp.StatusCode)" }

        $stream = $resp.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
        $reader = [System.IO.StreamReader]::new($stream)
        $firstMs = $null; $tokens = 0
        while ($true) {
            $line = $reader.ReadLine()
            if ($null -eq $line) { break }
            if ($line.StartsWith("event: token")) {
                if ($null -eq $firstMs) { $firstMs = $sw.ElapsedMilliseconds }
                $tokens++
            } elseif ($line.StartsWith("event: done")) { break }
        }
        $sw.Stop()
        $reader.Dispose(); $stream.Dispose()

        if ($null -eq $firstMs) { Write-Host ("  #{0} 无 token 返回" -f $i) -ForegroundColor Yellow; continue }
        $row = [pscustomobject]@{
            index = $i; firstTokenMs = $firstMs; totalMs = $sw.ElapsedMilliseconds
            tokens = $tokens; startedAt = $startedAt; session = $(if ($i -eq 1) { "cold" } else { "steady" })
        }
        $rows += $row
        Add-Content -Path $csvPath -Value ("{0},{1},{2},{3},{4},{5}" -f $row.index, $row.firstTokenMs, $row.totalMs, $row.tokens, $row.startedAt, $row.session) -Encoding UTF8
        if ($i % 10 -eq 0) { Write-Host ("  已采集 {0}/{1}" -f $i, $Count) -ForegroundColor DarkGray }
    } catch {
        Write-Host ("  #{0} 失败：{1}" -f $i, $_.Exception.Message) -ForegroundColor Yellow
    } finally {
        $client.Dispose()
    }
}

if ($rows.Count -eq 0) { Write-Host "没有有效样本，检查后端与模型服务是否已启动。" -ForegroundColor Red; exit 1 }

function Percentile($values, $p) {
    $sorted = $values | Sort-Object
    $idx = [int][Math]::Ceiling($p * $sorted.Count) - 1
    if ($idx -lt 0) { $idx = 0 }
    return $sorted[$idx]
}

$first = $rows | Where-Object { $_.session -eq "cold" } | ForEach-Object { $_.firstTokenMs }
$steady = $rows | Where-Object { $_.session -eq "steady" } | ForEach-Object { $_.firstTokenMs }
$all = $rows | ForEach-Object { $_.firstTokenMs }

Write-Host "`n=== 结果（$Label，n=$($rows.Count)）===" -ForegroundColor Cyan
"全部   P50={0}ms  P95={1}ms  P99={2}ms  mean={3}ms" -f (Percentile $all 0.50), (Percentile $all 0.95), (Percentile $all 0.99), [math]::Round(($all | Measure-Object -Average).Average, 0)
if ($first.Count -gt 0) { "首次   P50={0}ms（含建连，只 1 个样本，仅供参考）" -f $first[0] }
if ($steady.Count -gt 0) {
    "稳态   P50={0}ms  P95={1}ms  P99={2}ms" -f (Percentile $steady 0.50), (Percentile $steady 0.95), (Percentile $steady 0.99)
}
Write-Host "明细已写入：$csvPath" -ForegroundColor Green
Write-Host "判据（G3）：首 token P95 ≤ 1500ms" -ForegroundColor Gray
