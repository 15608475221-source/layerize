@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 启动「图像高清放大器」...
echo 浏览器打开: http://127.0.0.1:7861
python upscaler\server.py
pause
