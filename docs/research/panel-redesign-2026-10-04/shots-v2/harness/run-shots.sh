#!/bin/bash
# Runs on LXC 109: unpack the mocks, render, measure. Usage: run-shots.sh [SHOTS=0|1]
set -e
W=/root/panel-mock
cd "$W"
export FONTCONFIG_FILE="$W/fonts.conf"
export PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright
export SHOTS="${1:-1}"
rm -rf "$W/out"
/root/.local/bin/uv run --quiet --with playwright --with pillow python "$W/shoot.py" "$W/site" "$W/out"
