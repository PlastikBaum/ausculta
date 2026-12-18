# 一次性环境准备：装依赖、构建前端与服务、校验数据
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host '[1/4] Python 依赖'
python -m pip install -r requirements.txt

Write-Host '[2/4] 前端构建'
Push-Location src/web/client
npm install
npm run build
Pop-Location

Write-Host '[3/4] Go 服务构建'
Push-Location src/web/server
go build -o clinicalqa.exe .
Pop-Location

Write-Host '[4/4] 数据自检'
python src/check_data.py

Write-Host ''
Write-Host '完成。启动：'
Write-Host '  $env:DEEPSEEK_API_KEY="sk-..."'
Write-Host '  .\src\web\server\clinicalqa.exe -addr :8090 -root .'
