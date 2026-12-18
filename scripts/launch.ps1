# 桌面启动入口：先自愈（检查/重启服务与引擎），再打开浏览器
param([switch]$NoBrowser)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# 1) 自愈（doctor 会处理服务未启动、健康检查失败、引擎不响应等情况）
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'doctor.ps1') -Quiet

# 2) 若仍未起来，再兜底启动一次
$ok = $false
try { $ok = (Invoke-RestMethod 'http://localhost:8090/api/v1/health' -TimeoutSec 3).status -eq 'ok' } catch { }
if (-not $ok) {
    $exe = Join-Path $root 'src\web\server\clinicalqa.exe'
    Start-Process -FilePath $exe -ArgumentList @('-addr', ':8090', '-root', $root) `
        -WorkingDirectory (Join-Path $root 'src\web\server') -WindowStyle Hidden
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Milliseconds 400
        try { if ((Invoke-RestMethod 'http://localhost:8090/api/v1/health' -TimeoutSec 2).status -eq 'ok') { $ok = $true; break } } catch { }
    }
}

# 3) 打开浏览器
if (-not $NoBrowser) { Start-Process 'http://localhost:8090' }
if ($ok) { exit 0 } else { exit 1 }
