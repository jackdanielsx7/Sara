param(
    [switch]$Repair   # force-reinstall the whole stack (use when imports break)
)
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

Write-Host "Installing pinned CUDA 12.4 PyTorch + Unsloth QLoRA stack..." -ForegroundColor Cyan
& $VenvPy -m pip install --upgrade pip
if ($Repair) {
    & $VenvPy -m pip install --force-reinstall --no-cache-dir -r "D:\Jarvis\training\requirements-train.txt"
} else {
    & $VenvPy -m pip install -r "D:\Jarvis\training\requirements-train.txt"
}
if ($LASTEXITCODE -ne 0) { throw "pip install failed (exit $LASTEXITCODE)" }

Write-Host "`nVerifying the environment (torch + CUDA + torchvision + unsloth + trl)..." -ForegroundColor Cyan
& $VenvPy -c @"
# unsloth must be imported before transformers/trl so its patches land first
from unsloth import FastLanguageModel, is_bfloat16_supported
import torch, torchvision, transformers, trl
from transformers import AutoProcessor
from trl import SFTTrainer
assert torch.cuda.is_available(), 'CUDA is not available to PyTorch'
print('torch       ', torch.__version__)
print('torchvision ', torchvision.__version__)
print('transformers', transformers.__version__, '| trl', trl.__version__)
print('GPU         ', torch.cuda.get_device_name(0))
print('bf16        ', is_bfloat16_supported())
"@
if ($LASTEXITCODE -ne 0) { throw "Environment verification failed. Re-run: setup_train_env.bat -Repair" }

Write-Host "`nTraining environment ready! Next steps:" -ForegroundColor Green
Write-Host "  1. $VenvPy training\prepare_sara_dataset.py"
Write-Host "  2. $VenvPy training\train_sara_qlora.py --model 1.5b"
