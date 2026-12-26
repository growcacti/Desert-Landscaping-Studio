@echo off
cd /d "%~dp0"
py -3 studio_blender.py
if errorlevel 1 pause
