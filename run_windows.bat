@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
playwright install chromium
if not exist data mkdir data
echo 1688AI 智能商业中枢正在启动...
start "" http://127.0.0.1:8765
python -m server.app
pause
