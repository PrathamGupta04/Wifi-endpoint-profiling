$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
Write-Host "Stopping old copies..."
Get-NetTCPConnection -State Listen -LocalPort 5000,5173,5174,5175 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'watcher\.py|app\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Stop-Process -Name tshark,dumpcap -Force -ErrorAction SilentlyContinue
Start-Sleep 2
$py = "$root\venv\Scripts\python.exe"
Write-Host "Starting Flask API..."
Start-Process powershell -ArgumentList "-NoExit","-Command","`$host.UI.RawUI.WindowTitle='1 Flask API'; Set-Location '$root\backend'; & '$py' app.py"
Start-Sleep 6
Write-Host "Starting website..."
Start-Process powershell -ArgumentList "-NoExit","-Command","`$host.UI.RawUI.WindowTitle='2 Website'; Set-Location '$root\frontend'; npm run dev -- --port 5173 --strictPort"
Write-Host "Starting watchers..."
Start-Process powershell -ArgumentList "-NoExit","-Command","`$host.UI.RawUI.WindowTitle='3 Device watcher'; Set-Location '$root'; & '$py' backend\watcher.py"
Start-Sleep 3
Start-Process powershell -ArgumentList "-NoExit","-Command","`$host.UI.RawUI.WindowTitle='4 ML watcher'; Set-Location '$root'; & '$py' ml_watcher.py"
Start-Sleep 6
"--- health ---" | Out-File "$root\logs\demo_check.txt"
try { (Invoke-WebRequest -UseBasicParsing http://127.0.0.1:5000/api/health -TimeoutSec 5).Content | Out-File -Append "$root\logs\demo_check.txt" } catch { "API DOWN: $_" | Out-File -Append "$root\logs\demo_check.txt" }
Get-NetTCPConnection -State Listen -LocalPort 5000,5173,5174 -ErrorAction SilentlyContinue | Select LocalAddress,LocalPort,OwningProcess | Out-File -Append "$root\logs\demo_check.txt"
Start-Process "http://localhost:5173"
Write-Host "Done. You can close this window."
Start-Sleep 5
