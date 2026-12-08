# 一键停止全部容器（保留数据）
$ErrorActionPreference = "Stop"
$compose = Join-Path $PSScriptRoot "..\docker\docker-compose.yml"

Write-Host "==> 停止容器（保留数据卷）" -ForegroundColor Cyan
docker compose -f $compose stop
Write-Host "==> 完成。要连数据一起清空请用: docker compose -f docker/docker-compose.yml down -v" -ForegroundColor Green
