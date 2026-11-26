@echo off
cd /d "%~dp0"
set PY_EXE=C:\Users\hogri\AppData\Local\Python\pythoncore-3.12-64\python.exe
if not exist "%PY_EXE%" set PY_EXE=python
echo Launching SARA AGENT at http://127.0.0.1:8000 ...
"%PY_EXE%" -m app
pause
