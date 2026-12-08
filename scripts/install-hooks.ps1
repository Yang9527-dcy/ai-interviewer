# =============================================================================
# 安装 git 预提交钩子：提交前用 gitleaks 扫密钥（PRD R13）。
#
#   powershell -ExecutionPolicy Bypass -File scripts/install-hooks.ps1
#
# 钩子行为：
#   - 找到 gitleaks -> 扫描暂存区，发现密钥则阻断提交；
#   - 找不到 gitleaks -> 打印提示并放行（不阻断日常开发）。
# =============================================================================
$ErrorActionPreference = "Stop"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot

$gitDir = Join-Path $repoRoot ".git"
if (-not (Test-Path $gitDir)) { Write-Host "[FAIL] 当前目录不是 git 仓库根目录" -ForegroundColor Red; exit 1 }

$hooksDir = Join-Path $gitDir "hooks"
New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null
$hookPath = Join-Path $hooksDir "pre-commit"

$hook = @'
#!/bin/sh
# 自动生成：见 scripts/install-hooks.ps1
if ! command -v gitleaks >/dev/null 2>&1; then
  echo "[pre-commit] 未安装 gitleaks，跳过密钥扫描（安装后自动生效）"
  exit 0
fi
gitleaks protect --staged --redact --config .gitleaks.toml
status=$?
if [ $status -ne 0 ]; then
  echo "[pre-commit] 检测到疑似密钥，已阻断提交。确认无误可用 git commit --no-verify 跳过。"
fi
exit $status
'@

# 用 LF 写入，避免 Windows 下 CRLF 导致 sh 解释失败
[System.IO.File]::WriteAllText($hookPath, ($hook -replace "`r`n", "`n"))

if (Get-Command gitleaks -ErrorAction SilentlyContinue) {
    Write-Host "[OK]   钩子已安装，gitleaks 已就绪，提交前会自动扫描。" -ForegroundColor Green
} else {
    Write-Host "[OK]   钩子已安装，但当前未找到 gitleaks。" -ForegroundColor Yellow
    Write-Host "       安装方式之一：winget install -e --id Gitleaks.Gitleaks" -ForegroundColor Yellow
    Write-Host "       未安装期间钩子会打印提示并放行，不会阻断开发。" -ForegroundColor Yellow
}
Write-Host "       钩子文件：.git/hooks/pre-commit" -ForegroundColor Gray
