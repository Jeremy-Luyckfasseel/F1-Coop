@echo off
cd /d "%~dp0"
if not exist coop\__main__.py (
  echo Unzip the whole folder first: right-click the zip and choose Extract All.
  echo Then open F1 Co-op.cmd in the new folder.
  pause
  exit /b
)
if exist runtime\pythonw.exe (
  start "" runtime\pythonw.exe -X utf8 -m coop
) else (
  start "" pythonw -X utf8 -m coop
)
