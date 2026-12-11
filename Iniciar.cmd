@echo off
cd /d "%~dp0"
title Anime Nihongo
uv run python -m nihongo.servidor
if errorlevel 1 pause
