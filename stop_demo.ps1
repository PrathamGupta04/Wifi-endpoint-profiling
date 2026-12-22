# Closes old copies of the API, website and watchers so ports are free
Get-NetTCPConnection -State Listen -LocalPort 5000,5173,5174,5175 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'watcher\.py|app\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Stop-Process -Name tshark,dumpcap -Force -ErrorAction SilentlyContinue
Start-Sleep 2
Write-Host "Old copies stopped."
