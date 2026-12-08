# =============================================================================
# 编码守卫：不同文件类型对 BOM 的要求是**相反**的。
#
#   Java / Python / TS / SQL / YAML / JSON  -> 必须**无** BOM
#       javac 会把 BOM 当非法字符：error: 非法字符: '\ufeff'
#   PowerShell 脚本(.ps1)                   -> 必须**有** BOM
#       Windows PowerShell 5.1 对无 BOM 的文件按系统 ANSI(GBK) 解码，
#       中文注释里的字节会被误读成引号，直接报"缺少字符串终止符"，整个脚本无法解析。
#
# 这两条都是实测踩出来的：一次是 javac 报错，一次是 7 个脚本集体解析失败。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File scripts\check_encoding.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\check_encoding.ps1 -Fix
# =============================================================================
param([switch]$Fix)

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot

$noBomExtensions = @('.java', '.kt', '.py', '.ts', '.vue', '.sql', '.yml', '.yaml', '.json', '.toml')
$needBomExtensions = @('.ps1')

# core.quotePath=false：否则 git 会把中文路径转义成八进制，Test-Path 找不到文件，
# 守卫会静默跳过所有中文名文件（docs/03-*.md 就是这么被漏掉的）。
$tracked = git -c core.quotePath=false ls-files
$problems = 0
$checked = 0

foreach ($relative in $tracked) {
    $extension = [System.IO.Path]::GetExtension($relative).ToLower()
    $isNoBom = $noBomExtensions -contains $extension
    $isNeedBom = $needBomExtensions -contains $extension
    if (-not ($isNoBom -or $isNeedBom)) { continue }

    $full = Join-Path $repoRoot $relative
    if (-not (Test-Path $full)) { continue }

    $checked++
    $bytes = [System.IO.File]::ReadAllBytes($full)
    $hasBom = ($bytes.Length -ge 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191)

    if ($isNoBom -and $hasBom) {
        $problems++
        if ($Fix) {
            [System.IO.File]::WriteAllBytes($full, $bytes[3..($bytes.Length - 1)])
            Write-Host ("  [FIXED 去 BOM] " + $relative) -ForegroundColor Yellow
        } else {
            Write-Host ("  [多余 BOM] " + $relative + "  （javac 会报非法字符）") -ForegroundColor Red
        }
    } elseif ($isNeedBom -and (-not $hasBom)) {
        $problems++
        if ($Fix) {
            $text = [System.IO.File]::ReadAllText($full, [System.Text.Encoding]::UTF8)
            if ($text.Length -gt 0 -and $text[0] -eq [char]0xFEFF) { $text = $text.Substring(1) }
            [System.IO.File]::WriteAllText($full, $text, (New-Object System.Text.UTF8Encoding($true)))
            Write-Host ("  [FIXED 补 BOM] " + $relative) -ForegroundColor Yellow
        } else {
            Write-Host ("  [缺少 BOM] " + $relative + "  （PowerShell 5.1 会按 GBK 解析并报语法错）") -ForegroundColor Red
        }
    }
}

Write-Host ""
if ($problems -eq 0) {
    Write-Host ("编码检查通过：" + $checked + " 个文件") -ForegroundColor Green
    exit 0
}
if ($Fix) {
    Write-Host ("已修复 " + $problems + " 个文件，建议重新跑一次检查") -ForegroundColor Green
    exit 0
}
Write-Host ("发现 " + $problems + " 个编码问题。加 -Fix 自动修复。") -ForegroundColor Red
exit 1
