@echo off
setlocal
set "SENTINEL_ROOT=%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SENTINEL_ROOT%sentinel_launcher.ps1" -Mode Stop
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo Sentinel AI could not stop all tracked processes. Review the message above.
    pause
)
exit /b %EXIT_CODE%
