@echo off
rem Double-click to write a script for every topic in topics.txt.
rem Or drag another topics file (like topics_batch2.txt) onto this file.
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Could not find the .venv folder here. See README.md, Setup. & pause & exit /b 1)
call .venv\Scripts\activate.bat
python -c "import anthropic, elevenlabs, moviepy, imageio_ffmpeg, PIL, numpy" 2>nul || (echo Installing missing Python packages, one moment... & python -m pip install -q -U -r requirements.txt pydantic-core)
set "TOPICS=%~1"
if "%TOPICS%"=="" set "TOPICS=topics.txt"
python pipeline.py --script-only --topics-file "%TOPICS%"
pause
