@echo off
setlocal
cd /d "%~dp0"
set "COOP_PYTHON=%~dp0runtime\python.exe"
if not exist "%COOP_PYTHON%" set "COOP_PYTHON=python"
if /I "%~1"=="test" goto test
if /I "%~1"=="replay" goto replay
if /I "%~1"=="scan" goto inventory
if /I "%~1"=="compare" goto inventory
if /I "%~1"=="audit" goto inventory
if /I "%~1"=="template" goto inventory
if /I "%~1"=="validate" goto inventory
if /I "%~1"=="--probe" goto probe
"%COOP_PYTHON%" -X utf8 -m companion %*
exit /b %ERRORLEVEL%
:inventory
"%COOP_PYTHON%" -X utf8 -m companion.compat %*
exit /b %ERRORLEVEL%
:probe
"%COOP_PYTHON%" -X utf8 -m companion.udp_cli %*
exit /b %ERRORLEVEL%
:test
"%COOP_PYTHON%" -X utf8 -m unittest discover -s companion -t . -v
exit /b %ERRORLEVEL%
:replay
"%COOP_PYTHON%" -X utf8 -m companion.replay
exit /b %ERRORLEVEL%
