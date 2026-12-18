# 启动服务并打开浏览器
param([int]$Port = 8090)
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root 'src\web\server\clinicalqa.exe'
$url = "http://localhost:$Port"

if (-not (Test-Path $exe)) {
    Write-Host "未找到 $exe，请先运行 scripts\setup.ps1" -ForegroundColor Red
    Read-Host "按回车退出"
    exit 1
}

$listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
    Write-Host "启动服务（端口 $Port）…"
    Start-Process -FilePath $exe -ArgumentList @('-addr', ":$Port", '-root', $root) `
        -WorkingDirectory (Join-Path $root 'src\web\server') -WindowStyle Hidden
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 400
        try { Invoke-RestMethod "$url/api/v1/health" | Out-Null; break } catch { }
    }
}

Write-Host "打开 $url"
Start-Process $url
