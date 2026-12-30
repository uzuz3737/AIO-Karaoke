@echo off
setlocal

call "%~dp0run-webui.bat" --update %*
set "KARAOKE_EXIT=%ERRORLEVEL%"
if not "%KARAOKE_EXIT%"=="0" if "%~1"=="" pause
endlocal & exit /b %KARAOKE_EXIT%
