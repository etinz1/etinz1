@echo off
rem Double-click: voices every saved script, renders the videos, then opens the output folder.
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Could not find the .venv folder here. See README.md, Setup. & pause & exit /b 1)
call .venv\Scripts\activate.bat
python -c "import anthropic, elevenlabs, moviepy, imageio_ffmpeg, PIL, numpy" 2>nul || (echo Installing missing Python packages, one moment... & python -m pip install -q -U -r requirements.txt pydantic-core)
python pipeline.py --voice-pending
python pipeline.py --video-pending
start "" "%~dp0output"
pause
