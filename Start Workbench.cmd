@echo off
setlocal
cd /d "%~dp0"
if not exist ice-shot.sqlite (
    python -B tools\build.py
    if errorlevel 1 goto :failure
)
python -B tools\desktop.py --port 0 --open
if errorlevel 1 goto :failure
exit /b 0
:failure
echo Could not start the workbench. Check Python 3.11+ and the error above.
pause
exit /b 1
