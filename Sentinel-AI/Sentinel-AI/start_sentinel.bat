@echo off
setlocal
set "SENTINEL_ROOT=%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SENTINEL_ROOT%sentinel_launcher.ps1" -Mode Start
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo Sentinel AI launcher exited with an error. Review the message above and the logs under storage\launcher\logs.
    pause
)
exit /b %EXIT_CODE%
