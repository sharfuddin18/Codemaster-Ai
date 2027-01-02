# Codemaster on the command line. For help: .\ai.ps1 --help
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { Write-Host 'Run .\setup.ps1 first.' -ForegroundColor Red; exit 1 }
$tool = Join-Path $PSScriptRoot 'cli_tools\ai.py'
if ($MyInvocation.ExpectingInput) { $input | & $python $tool @args } else { & $python $tool @args }
exit $LASTEXITCODE
