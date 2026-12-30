@echo off
setlocal

pushd "%~dp0" || exit /b 1

py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 goto python312

py -3.11 -c "import sys" >nul 2>&1
if not errorlevel 1 goto python311

py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto python3

python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto python_path

echo Python 3.11 or newer is required. Install Python 3.12 from https://www.python.org/downloads/windows/ and run this launcher again.
set "KARAOKE_EXIT=1"
goto finish

:python312
set "KARAOKE_LAUNCHER=py -3.12"
goto launch

:python311
set "KARAOKE_LAUNCHER=py -3.11"
goto launch

:python3
set "KARAOKE_LAUNCHER=py -3"
goto launch

:python_path
set "KARAOKE_LAUNCHER=python"

:launch
%KARAOKE_LAUNCHER% -X utf8 karaoke.py launch --open %*
set "KARAOKE_EXIT=%ERRORLEVEL%"

:finish
popd
if not "%KARAOKE_EXIT%"=="0" if "%~1"=="" pause
endlocal & exit /b %KARAOKE_EXIT%
