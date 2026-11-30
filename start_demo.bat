@echo off
setlocal enabledelayedexpansion
title FairSplit — Demo Launcher
color 0A
cls

echo.
echo  ====================================================================
echo    /\   FairSplit Demo Launcher
echo   /  \  EC2 Startup  *  Nagios  *  SSM Tunnel  *  Auto-Shutdown
echo  /----\
echo  ====================================================================
echo.

:: ─── Prerequisite checks ────────────────────────────────────────────────────

echo [1/4] Checking Python...
where python >nul 2>&1
if errorlevel 1 (
    echo.
    echo   ERROR: Python not found.
    echo   Install from https://www.python.org/downloads/
    echo   Make sure "Add Python to PATH" is checked during install.
    pause & exit /b 1
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo         %%v

echo.
echo [2/4] Checking AWS CLI...
where aws >nul 2>&1
if errorlevel 1 (
    echo.
    echo   ERROR: AWS CLI not found.
    echo   Install from https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
    pause & exit /b 1
)
for /f "tokens=*" %%v in ('aws --version 2^>^&1') do echo         %%v

echo.
echo [3/4] Checking AWS credentials...
aws sts get-caller-identity >nul 2>&1
if errorlevel 1 (
    aws sts get-caller-identity --no-verify-ssl >nul 2>&1
    if errorlevel 1 (
        echo.
        echo   ERROR: AWS credentials not configured or expired.
        echo   Run:  aws configure
        pause & exit /b 1
    )
    echo         Credentials OK ^(SSL fallback^)
) else (
    echo         Credentials OK
)

echo.
echo [4/4] Checking boto3...
python -c "import boto3" >nul 2>&1
if errorlevel 1 (
    echo         Installing boto3...
    pip install boto3 --quiet >nul 2>&1
    if errorlevel 1 (
        pip install boto3 --quiet --trusted-host pypi.org --trusted-host files.pythonhosted.org
    )
)
echo         boto3 OK

:: ─── Launch ─────────────────────────────────────────────────────────────────

echo.
echo  ====================================================================
echo   All checks passed. Starting FairSplit demo environment...
echo   (Press Ctrl+C at any time to shut everything down)
echo  ====================================================================
echo.

set "SCRIPT=%~dp0scripts\demo\demo_startup.py"

if not exist "%SCRIPT%" (
    echo   ERROR: Cannot find %SCRIPT%
    echo   Run this bat file from the FairSplit repo root directory.
    pause & exit /b 1
)

python "%SCRIPT%"

echo.
echo   Session ended. Press any key to close...
pause >nul
endlocal
