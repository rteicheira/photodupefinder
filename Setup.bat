@echo off
rem One-time setup: makes a private Python environment in this folder and installs the image libraries.
setlocal
cd /d "%~dp0"
title Photo Dupe Finder setup

set "PY="
where py >nul 2>nul && (py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul && set "PY=py -3")
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul && set "PY=python"
)

if not defined PY (
  echo Python 3.10 or newer was not found on this computer.
  echo.
  choice /M "Install Python 3.12 now with winget (just for your user account)"
  if errorlevel 2 (
    echo Install Python from https://www.python.org/downloads/ and run Setup.bat again.
    pause
    exit /b 1
  )
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  echo.
  echo Python is installed. Close this window and double-click Setup.bat once more.
  pause
  exit /b 0
)

echo Using %PY%
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || (echo Could not create the Python environment. & pause & exit /b 1)
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Installing libraries failed. & pause & exit /b 1)
".venv\Scripts\python.exe" -c "from photodupe import imaging; print('Reads:', ', '.join(sorted(e[1:].upper() for e in imaging.supported_extensions())))"
echo Making the "Photo Dupe Finder" shortcut in this folder...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcut.ps1"
echo.
echo Setup finished. Double-click the "Photo Dupe Finder" shortcut to start.
pause
