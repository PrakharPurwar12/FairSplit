@echo off
setlocal enabledelayedexpansion

:: ============================================================================
::  FairSplit — Demo Launcher
::  Double-click this file (or run from terminal) before your presentation.
::
::  What it does:
::    1. Checks AWS CLI and Python are available
::    2. Starts both EC2 instances (Ops + App)
::    3. Waits until they are running
::    4. Auto-detects your current IP and updates the Ops Security Group
::    5. Ensures Nagios and Docker Compose are active on the nodes
::    6. Fetches the Nagios admin password from the server
::    7. Checks the FairSplit app health endpoint
::    8. Prints all URLs, credentials, and demo commands in a clear summary
::
::  Optional flags (passed through to Python script):
::    --ssm-tunnel          Use SSM port-forward instead of direct IP
::    --open-browser        Auto-open browser tabs
::    --reset-nagios-pass   Reset Nagios password (e.g. --reset-nagios-pass Demo1234)
::    --skip-sg-update      Skip security group IP update
:: ============================================================================

title FairSplit Demo Launcher
color 1F
cls

echo.
echo  ====================================================================
echo   ^|^|  FairSplit Demo Launcher — Starting up...                    ^|^|
echo  ====================================================================
echo.

:: ─────────────────────────────────────────────────────────────────────────────
:: STEP 0: Check prerequisites
:: ─────────────────────────────────────────────────────────────────────────────

echo [CHECK] Looking for Python...
where python >nul 2>&1
if errorlevel 1 (
    echo.
    echo   [ERROR] Python not found. Please install Python 3.12+ and add it to PATH.
    echo   Download: https://www.python.org/downloads/
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do (
    echo   Found: %%v
)

echo.
echo [CHECK] Looking for AWS CLI...
where aws >nul 2>&1
if errorlevel 1 (
    echo.
    echo   [ERROR] AWS CLI not found. Please install AWS CLI v2.
    echo   Download: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('aws --version 2^>^&1') do (
    echo   Found: %%v
)

echo.
echo [CHECK] Verifying AWS credentials...
aws sts get-caller-identity >nul 2>&1
if errorlevel 1 (
    echo.
    echo   [ERROR] AWS credentials not configured or expired.
    echo   Run:  aws configure
    echo   Or set environment variables: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
    pause
    exit /b 1
)
echo   AWS credentials OK

echo.
echo [CHECK] Checking boto3 Python package...
python -c "import boto3" >nul 2>&1
if errorlevel 1 (
    echo   boto3 not found. Installing...
    pip install boto3 --quiet
    if errorlevel 1 (
        echo   [ERROR] Failed to install boto3. Run: pip install boto3
        pause
        exit /b 1
    )
    echo   boto3 installed OK
) else (
    echo   boto3 OK
)

:: ─────────────────────────────────────────────────────────────────────────────
:: STEP 1: Determine script location and run the Python launcher
:: ─────────────────────────────────────────────────────────────────────────────

echo.
echo.
echo  ====================================================================
echo   All checks passed. Launching FairSplit Demo Startup Script...
echo  ====================================================================
echo.

:: Determine the repo root (parent of this bat file's location)
set "SCRIPT_DIR=%~dp0"
set "PYTHON_SCRIPT=%SCRIPT_DIR%scripts\demo\demo_startup.py"

:: Check the Python script exists
if not exist "%PYTHON_SCRIPT%" (
    echo   [ERROR] Cannot find: %PYTHON_SCRIPT%
    echo   Make sure you are running this from the FairSplit repo root.
    pause
    exit /b 1
)

:: Forward all arguments from the bat file to the Python script
python "%PYTHON_SCRIPT%" %*

:: ─────────────────────────────────────────────────────────────────────────────
:: STEP 2: Keep terminal open so user can read the summary
:: ─────────────────────────────────────────────────────────────────────────────

if errorlevel 1 (
    echo.
    echo   [!] The startup script exited with an error. See output above.
    echo.
)

echo.
echo   Press any key to close this window...
pause >nul
endlocal
