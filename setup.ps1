# Prepares Codemaster on a computer. Needs Python 3.12 and Ollama. Safe to run again.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Host 'Creating the private Python environment...'
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Host 'Python 3.12 is needed: https://www.python.org/downloads/' -ForegroundColor Red; exit 1 }
}
Write-Host 'Installing packages (about 50 MB)...'
& $python -m pip install --quiet --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host 'Package install failed.' -ForegroundColor Red; exit 1 }
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host 'Ollama is needed: https://ollama.com/download' -ForegroundColor Red; exit 1
}
Write-Host ''
Write-Host 'Codemaster is ready. It uses two Ollama models. If you do not have them yet, run:' -ForegroundColor Green
Write-Host '  ollama pull qwen2.5-coder:7b      (4.7 GB, writes the code)'
Write-Host '  ollama pull nomic-embed-text      (274 MB, searches your files)'
Write-Host 'Then start it with: .\start.ps1'
