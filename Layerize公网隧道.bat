@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo   Layerize 公网隧道 (命名隧道 · 固定域名)
echo   域名: https://layerize.dengqile.online
echo   (Layerize Web 本体需先在 7860 跑着)
echo ================================================
cloudflared.exe tunnel --config %USERPROFILE%\.cloudflared\layerize-config.yml run layerize
pause
