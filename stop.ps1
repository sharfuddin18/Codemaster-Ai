# Stops Codemaster. Ollama keeps running; it frees its memory by itself after a few minutes.
$file = Join-Path $PSScriptRoot 'data\server.pid'
$id = if (Test-Path $file) { (Get-Content $file -TotalCount 1) -as [int] }
$process = if ($id) { Get-CimInstance Win32_Process -Filter "ProcessId = $id" }
# Process numbers are reused by Windows, so check that this one is really Codemaster
if ($process -and $process.CommandLine -like '*app.main:app*') {
    taskkill /PID $id /T /F | Out-Null
    Write-Host 'Codemaster stopped.' -ForegroundColor Green
} else {
    Write-Host 'Codemaster is not running.'
}
Remove-Item $file -ErrorAction SilentlyContinue
