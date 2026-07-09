@echo off
chcp 65001 >nul
cd /d %~dp0
set PYTHONPATH=%~dp0
echo 正在启动 Layerize Web 服务...
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:7860"
python web\server.py
pause
