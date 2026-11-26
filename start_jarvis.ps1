$PythonExe = "C:\Users\hogri\AppData\Local\Python\pythoncore-3.12-64\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}
Set-Location $PSScriptRoot
Write-Host "Starting J.A.R.V.I.S. on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
& $PythonExe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
