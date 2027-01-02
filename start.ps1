# Starts Codemaster. No administrator rights and no Docker needed.
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { Write-Host 'Run .\setup.ps1 first.' -ForegroundColor Red; exit 1 }

$port = 8000
if (Test-Path .env) {
    $line = Select-String -Path .env -Pattern '^\s*PORT\s*=\s*(\d+)' | Select-Object -Last 1
    if ($line) { $port = [int]$line.Matches[0].Groups[1].Value }
}
if ($env:PORT) { $port = [int]$env:PORT }
$url = "http://127.0.0.1:$port"
$logs = Join-Path $PSScriptRoot 'data\logs'
New-Item -ItemType Directory -Force $logs | Out-Null

function Get-Json($address) { try { Invoke-RestMethod $address -TimeoutSec 5 } catch { $null } }

# 1. Is something already using the port?
$busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($busy) {
    $root = Get-Json "$url/"
    if ($root.service -eq 'Codemaster-AI') { Write-Host "Codemaster is already running at $url" -ForegroundColor Green; exit 0 }
    Write-Host "Port $port is used by another program." -ForegroundColor Red
    Write-Host 'If it is the old Docker version, stop it with: docker stop codemaster-ai-pro'
    Write-Host 'Or choose another port by adding a line such as PORT=8010 to the .env file.'
    exit 1
}

# 2. Ollama
$ollama = 'http://127.0.0.1:11434/api/tags'
if (-not (Get-Json $ollama)) {
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { Write-Host 'Ollama is not installed: https://ollama.com/download' -ForegroundColor Red; exit 1 }
    Write-Host 'Starting Ollama...'
    Start-Process ollama -ArgumentList 'serve' -WindowStyle Hidden
    for ($i = 0; $i -lt 30 -and -not (Get-Json $ollama); $i++) { Start-Sleep 1 }
    if (-not (Get-Json $ollama)) { Write-Host 'Ollama did not start.' -ForegroundColor Red; exit 1 }
}

# 3. Codemaster
Write-Host 'Starting Codemaster...'
$server = Start-Process $python -ArgumentList '-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', $port `
    -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $logs 'server.out.log') -RedirectStandardError (Join-Path $logs 'server.log')
Set-Content (Join-Path $PSScriptRoot 'data\server.pid') $server.Id
$health = $null
for ($i = 0; $i -lt 60 -and -not $health -and -not $server.HasExited; $i++) { Start-Sleep 1; $health = Get-Json "$url/health" }
if (-not $health) {
    Write-Host 'Codemaster did not start. The last lines of data\logs\server.log:' -ForegroundColor Red
    Get-Content (Join-Path $logs 'server.log') -Tail 15
    exit 1
}
Invoke-RestMethod "$url/activate" -Method Post | Out-Null

Write-Host "Codemaster is running at $url" -ForegroundColor Green
foreach ($name in $health.missing_models) { Write-Host "Missing model. Run: ollama pull $name" -ForegroundColor Yellow }
Write-Host 'Try:   .\ai.ps1 ask "what can you do?"'
Write-Host 'Stop:  .\stop.ps1'
