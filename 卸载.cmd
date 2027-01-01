@echo off
chcp 65001 >nul
py -3 -B -X utf8 "%~dp0setup.py" --remove
if errorlevel 1 (pause & exit /b 1)
pause
