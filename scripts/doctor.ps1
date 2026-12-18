# 运行自愈：检查服务/引擎/数据，能修的直接修，修不了的说清哪一项
# 用法：powershell -File scripts\doctor.ps1 [-Quiet]
param([switch]$Quiet)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$exe = Join-Path $root 'src\web\server\clinicalqa.exe'
$python = 'D:\ProgramData\Anaconda3\python.exe'
$base = 'http://localhost:8090'
$fixes = @()
$problems = @()

function Say($msg) { if (-not $Quiet) { Write-Host $msg } }

# 1) 服务是否在跑
$listen = Get-NetTCPConnection -LocalPort 8090 -State Listen -ErrorAction SilentlyContinue
$healthy = $false
try { $healthy = (Invoke-RestMethod "$base/api/v1/health" -TimeoutSec 3).status -eq 'ok' } catch { }

if (-not $healthy) {
    $problems += '服务未响应'
    if ($listen) {
        Say '服务端口被占用但健康检查失败，重启…'
        $listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
        Start-Sleep -Seconds 1
    }
    Say '启动服务…'
    Start-Process -FilePath $exe -ArgumentList @('-addr', ':8090', '-root', $root) `
        -WorkingDirectory (Join-Path $root 'src\web\server') -WindowStyle Hidden
    Start-Sleep -Seconds 5
    try {
        $healthy = (Invoke-RestMethod "$base/api/v1/health" -TimeoutSec 5).status -eq 'ok'
        if ($healthy) { $fixes += '服务已重启并恢复' }
    } catch { }
    if (-not $healthy) { $problems += '服务启动后仍不健康' }
} else {
    Say '服务健康 OK'
}

# 2) 引擎能否正常响应（kg_search 是最轻的任务，验证图谱加载）
if ($healthy) {
    try {
        $payload = '{"task":"kg_search","query":"AHF","limit":1}'
        $out = $payload | & $python (Join-Path $root 'src\rag_engine.py') 2>$null
        $json = $out | ConvertFrom-Json
        if ($json.total -ge 1) {
            Say '引擎 OK（图谱可检索）'
        } else {
            $problems += '引擎返回空图谱结果'
        }
    } catch {
        $problems += '引擎调用失败'
    }
}

# 3) 数据自检
$check = & $python (Join-Path $root 'src\check_data.py') 2>&1
if ($LASTEXITCODE -ne 0) {
    $problems += '数据自检未通过：' + (($check | Select-Object -Last 1) -join '')
} else {
    Say '数据自检 OK'
}

# 4) 推荐条目与数据库
$recs = Join-Path $root 'data\processed\recommendations.jsonl'
if (Test-Path $recs) {
    $n = (Get-Content $recs -Encoding utf8 | Measure-Object -Line).Lines
    Say "推荐条目 $n 条"
} else {
    $problems += '缺少 recommendations.jsonl（需重跑 build_recommendations.py）'
}
if (-not (Test-Path (Join-Path $root 'data\app.db'))) {
    $problems += '缺少 data\app.db（首次启动会自动创建）'
}

# 5) 结果
$logDir = Join-Path $root 'data\logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
$state = if ($problems.Count -eq 0) { 'OK' } else { 'PROBLEMS: ' + ($problems -join ' | ') }
$fixed = if ($fixes.Count -gt 0) { ' FIXED: ' + ($fixes -join ' | ') } else { '' }
Add-Content -LiteralPath (Join-Path $logDir 'doctor.log') -Value "$stamp  $state$fixed" -Encoding UTF8

Say ''
if ($problems.Count -eq 0) {
    Say '全部正常'
    exit 0
}
Write-Host '发现问题：' -ForegroundColor Yellow
$problems | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
if ($fixes.Count -gt 0) {
    Write-Host '已自动修复：' -ForegroundColor Green
    $fixes | ForEach-Object { Write-Host "  - $_" -ForegroundColor Green }
}
exit 1
