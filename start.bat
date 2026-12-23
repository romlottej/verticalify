@echo off
cd /d "%~dp0"
for %%t in (uv ffmpeg ffprobe) do where %%t >nul 2>nul || (echo %%t is missing. Install it first, see README.md. & pause & exit /b 1)
uv run --no-dev --extra window --extra speaker python app.py %* || pause
