$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$python = Join-Path (Get-Location) '.venv/Scripts/python.exe'
if (-not (Test-Path $python)) {
    throw '请先运行：py -3.12 -m venv .venv，然后运行 .venv/Scripts/python.exe -m pip install -r requirements.txt'
}
$port = if ($env:OFFICE_PORT) { $env:OFFICE_PORT } else { '8000' }
& $python -m uvicorn backend.main:app --host 127.0.0.1 --port $port
exit $LASTEXITCODE
