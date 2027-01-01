@echo off
chcp 65001 >nul
py -3 -B -X utf8 "%~dp0plugins\shangzi-sessions\app.py" window
if errorlevel 1 (pause & exit /b 1)
