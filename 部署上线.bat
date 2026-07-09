@echo off
chcp 65001 >nul
cd /d %~dp0
set PYTHONPATH=%~dp0
set LAYERIZE_PORT=7860
echo 正在以生产模式启动 Layerize(内网可访问)...
python serve_prod.py
pause
