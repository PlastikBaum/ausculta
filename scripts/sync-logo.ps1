# 把 assets/logo 同步到前端 public（改 logo 后跑一次）
$root = Split-Path -Parent $PSScriptRoot
$pub  = Join-Path $root 'src\web\client\public'
Copy-Item "$root\assets\logo\app.ico"      "$pub\favicon.ico"  -Force
Copy-Item "$root\assets\logo\logo-64.png"  "$pub\logo-64.png"  -Force
Copy-Item "$root\assets\logo\logo-256.png" "$pub\logo-256.png" -Force
Write-Host '图标已同步，重新构建前端生效：cd src/web/client && npm run build'
