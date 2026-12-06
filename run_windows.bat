@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist data mkdir data
echo.
echo 1688AI 智能商业中枢正在启动...
echo 浏览器打开：http://127.0.0.1:8765
echo 按 Ctrl+C 可停止服务。
python -m server.app
pause
