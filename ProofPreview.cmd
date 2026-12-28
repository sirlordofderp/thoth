@echo off
setlocal
if "%LOCALAPPDATA%"=="" exit /b 1
call "%~dp0Thoth.cmd" --profile "%LOCALAPPDATA%\Thoth\companion-preview"
