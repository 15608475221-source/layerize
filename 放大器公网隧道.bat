@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo   放大器公网隧道 (命名隧道 · 固定域名)
echo   域名: https://upscaler.dengqile.online
echo   (放大器本体需先在 7861 跑着)
echo ================================================
cloudflared.exe tunnel --config %USERPROFILE%\.cloudflared\upscaler-config.yml run upscaler
pause
