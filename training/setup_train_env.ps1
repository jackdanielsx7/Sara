$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$PyExe = "C:\Users\hogri\AppData\Local\Python\pythoncore-3.12-64\python.exe"
if (-not (Test-Path $PyExe)) { $PyExe = "python" }

$VenvDir = "D:\Jarvis\.venv-train"
if (-not (Test-Path $VenvDir)) {
    Write-Host "Creating isolated training venv at $VenvDir ..." -ForegroundColor Cyan
    & $PyExe -m venv $VenvDir
}

$VenvPy = "$VenvDir\Scripts\python.exe"
Write-Host "Upgrading pip and installing CUDA PyTorch + Unsloth QLoRA stack..." -ForegroundColor Cyan
& $VenvPy -m pip install --upgrade pip
& $VenvPy -m pip install --force-reinstall --index-url https://download.pytorch.org/whl/cu124 torch torchvision torchaudio
& $VenvPy -m pip install -r "D:\Jarvis\training\requirements-train.txt"

Write-Host "`nTraining environment ready! Next steps:" -ForegroundColor Green
Write-Host "  1. $VenvPy training\prepare_sara_dataset.py"
Write-Host "  2. $VenvPy training\train_sara_qlora.py --model 1.5b"
