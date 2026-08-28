@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m agent --mock --no-session "列出当前目录"
pause

