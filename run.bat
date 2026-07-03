@echo off
setlocal
chcp 65001 >nul 2>&1
title AI 3D Scanner
cd /d "%~dp0"

echo.
echo  ==========================================
echo   AI 3D Scanner
echo  ==========================================
echo.

set "PYEXE=venv\Scripts\python.exe"

if exist "%PYEXE%" goto :install

echo  [..] First time setup - looking for Python...

set "PYFOUND="

where python >nul 2>&1
if not errorlevel 1 (
    python -m venv venv
    if exist "%PYEXE%" set "PYFOUND=1"
)

if not defined PYFOUND (
    where py >nul 2>&1
    if not errorlevel 1 (
        py -m venv venv
        if exist "%PYEXE%" set "PYFOUND=1"
    )
)

if not defined PYFOUND (
    for %%V in (314 313 312 311 310) do (
        if not defined PYFOUND if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
            "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" -m venv venv
            if exist "%PYEXE%" set "PYFOUND=1"
        )
    )
)

if not defined PYFOUND (
    for %%V in (313 312 311) do (
        if not defined PYFOUND if exist "C:\Python%%V\python.exe" (
            "C:\Python%%V\python.exe" -m venv venv
            if exist "%PYEXE%" set "PYFOUND=1"
        )
    )
)

if not defined PYFOUND (
    echo.
    echo  [ERROR] Python was not found on this computer.
    echo  Please install it from https://python.org and run this file again.
    echo.
    pause
    exit /b 1
)

:install
echo  [..] Checking packages, this can take a minute the first time...
"%PYEXE%" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo.
    echo  [ERROR] Package install failed. Check your internet connection and try again.
    echo.
    pause
    exit /b 1
)
echo  [OK] Ready
echo.

set PYTHONIOENCODING=utf-8
"%PYEXE%" launch.py

echo.
echo  Server stopped.
pause
