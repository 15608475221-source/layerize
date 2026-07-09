@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在以生产模式上线「图像高清放大器」(waitress)...
python upscaler\serve_prod.py
pause
