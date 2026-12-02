@echo off
rem Double-click to get the latest pipeline files. Your .env, topics.txt and output stay as they are.
cd /d "%~dp0"
set "BASE=https://raw.githubusercontent.com/etinz1/etinz1/claude/chaplain-first-render/chaplain-pipeline"
for %%F in (pipeline.py video.py captions.py publish.py system_prompt.xml requirements.txt README.md .env.example make_videos.bat write_scripts.bat send_to_postiz.bat topics_batch2.txt) do (
  curl -fsSL -o "%%F.new" "%BASE%/%%F" && (move /y "%%F.new" "%%F" >nul & echo Updated %%F) || (del "%%F.new" 2>nul & echo Could not download %%F)
)
if not exist topics.txt curl -fsSL -o topics.txt "%BASE%/topics.txt"
if not exist .venv\Scripts\activate.bat (echo Could not find the .venv folder here. See README.md, Setup. & pause & exit /b 1)
call .venv\Scripts\activate.bat
python -m pip install -q -U -r requirements.txt
python -c "import anthropic, elevenlabs, moviepy, imageio_ffmpeg, PIL, numpy" 2>nul || (echo Installing missing Python packages, one moment... & python -m pip install -q -U -r requirements.txt pydantic-core)
echo.
echo All up to date.
pause
