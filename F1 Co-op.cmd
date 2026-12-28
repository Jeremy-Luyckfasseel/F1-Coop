@echo off
cd /d "%~dp0"
if exist runtime\pythonw.exe (
  start "" runtime\pythonw.exe -X utf8 -m coop
) else (
  start "" pythonw -X utf8 -m coop
)
