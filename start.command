#!/bin/sh
# Mac: double-click. Linux: run it.
cd "$(dirname "$0")" || exit 1
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin"
for t in uv ffmpeg ffprobe; do command -v $t >/dev/null || { echo "$t is missing. Install it first, see README.md."; exit 1; }; done
exec uv run --no-dev --extra window --extra speaker python app.py "$@"
