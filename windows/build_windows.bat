@echo off
REM Doble clic: compila RawFlow.exe y deja su instalador en ..\INSTALADORES\WINDOWS (ver build_windows.ps1).
title Compilar RawFlow para Windows
where pwsh >nul 2>nul && (set "PS=pwsh") || (set "PS=powershell")
%PS% -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1"
echo.
pause
