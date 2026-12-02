@echo off
rem Double-click after you've watched your new videos: sends each one to Postiz as a draft.
rem Nothing is published. You schedule each draft yourself in Postiz.
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Could not find the .venv folder here. See README.md, Setup. & pause & exit /b 1)
call .venv\Scripts\activate.bat
python publish.py
pause
