@echo off
rem boneCODE launcher for Windows (cmd / PowerShell).
setlocal
set DIR=%~dp0
if "%BONECODE_HOME%"=="" set BONECODE_HOME=%DIR%

set PYTHONPATH=%DIR%pydeps;%PYTHONPATH%

rem Playwright needs a Node >= 20; the bundle ships node.exe.gz -> node.exe
set PY=python
where python >nul 2>nul || set PY=py

"%PY%" "%DIR%cli.py" %*
endlocal
