# 一键跑全部测试
# 用法：powershell -File scripts\test_all.ps1 [-SkipEval]
param([switch]$SkipEval)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONIOENCODING = 'utf-8'

$fail = 0
function Step($name, $block) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    & $block
    if ($LASTEXITCODE -ne 0) {
        Write-Host "!!! $name 失败" -ForegroundColor Red
        $script:fail++
    }
}

Step '清理历史测试会话' { python scripts\clean_test_data.py }

Step '存储单元测试（Go）' {
    Push-Location src\web\server
    go test ./...
    Pop-Location
}

Step '引擎单元测试（Python）' {
    python tests\test_engine_units.py
}

# 服务需在运行
$health = $null
try { $health = Invoke-RestMethod 'http://localhost:8090/api/v1/health' -TimeoutSec 3 } catch { }
if (-not $health) {
    Write-Host '服务未运行，启动中…' -ForegroundColor Yellow
    Start-Process -FilePath "$root\src\web\server\clinicalqa.exe" `
        -ArgumentList @('-addr', ':8090', '-root', $root) `
        -WorkingDirectory "$root\src\web\server" -WindowStyle Hidden
    Start-Sleep -Seconds 5
}

Step '接口测试' { python tests\test_e2e.py --long-turns 6 }
Step '界面测试' { node tests\test_ui_smoke.mjs http://localhost:8090 }
Step '清理界面测试会话' { python scripts\clean_test_data.py }

Write-Host '等待限流窗口…' -ForegroundColor Yellow
Start-Sleep -Seconds 62
Step '访客链路测试' { node tests\test_guest_flow.mjs http://localhost:8090 }
Step '清理访客测试会话' { python scripts\clean_test_data.py }

if (-not $SkipEval) {
    Step '回答质量评测（含门禁）' {
    $env:RAG_TEMPERATURE = '0'
    $env:RAG_FAST = '1'
    python tests\eval_quality_v2.py --limit 20 --gate
    Remove-Item Env:RAG_FAST -ErrorAction SilentlyContinue
}
}

Step '清理本次测试会话' { python scripts\clean_test_data.py }

Write-Host ''
if ($fail -eq 0) {
    Write-Host '全部通过' -ForegroundColor Green
} else {
    Write-Host "$fail 组失败" -ForegroundColor Red
}
exit $fail
