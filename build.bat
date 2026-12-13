@echo off
setlocal
cd /d "%~dp0"

set "PY=python"
where python >nul 2>nul
if errorlevel 1 set "PY=py -3"

echo [1/3] Creating build environment
if not exist .build-venv %PY% -m venv .build-venv
if errorlevel 1 goto fail
call .build-venv\Scripts\activate.bat
python -m pip install -U pip
pip install -r requirements-build.txt
if errorlevel 1 goto fail

echo [2/3] Building exe
pyinstaller --noconfirm --clean auto_ow.spec
if errorlevel 1 goto fail

echo.
echo [3/3] Done: dist\AutoOw.exe
pause
exit /b 0

:fail
echo.
echo Build failed. Read the messages above.
pause
exit /b 1
