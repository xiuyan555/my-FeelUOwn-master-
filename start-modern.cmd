@echo off
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "QT_QPA_PLATFORM="

rem Prefer the interpreter that has PyQt6 + QtMultimedia installed.
set "PYTHON="
if exist ".venv-gui\Scripts\python.exe" set "PYTHON=.venv-gui\Scripts\python.exe"
if not defined PYTHON if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if not defined PYTHON if exist ".venv-uv\Scripts\python.exe" set "PYTHON=.venv-uv\Scripts\python.exe"
if not defined PYTHON (
    echo [ERROR] No virtual environment found under .venv-gui / .venv / .venv-uv.
    echo Install the project dependencies first, or run the app with your own Python.
    pause
    exit /b 1
)

"%PYTHON%" "run_modern.py" --no-server --debug
if errorlevel 1 pause
endlocal
