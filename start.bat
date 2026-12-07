@echo off
setlocal
cd /d "%~dp0"
title AI Quiz Launcher

echo ============================================
echo   AI Quiz - starting backend and frontend
echo ============================================
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
if errorlevel 1 goto failed

echo.
echo Done. The app should open in your browser shortly.
echo Keep the two PowerShell windows open. Close them to stop the services.
echo.
pause
exit /b 0

:failed
echo.
echo Startup failed. Please read the message above.
pause
exit /b 1
