@echo off
cd /d "%~dp0"
py -3 plant_csv_manager.py
if errorlevel 1 pause
