@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if not defined SQ_OPEN set SQ_OPEN=1
python -B app.py
if errorlevel 1 pause
