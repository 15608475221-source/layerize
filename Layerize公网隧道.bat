@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo   Layerize 公网隧道 (cloudflared 快速隧道)
echo   注意: 每次重启,公网网址都会变!
echo   启动后看下面输出里的 https://xxx.trycloudflare.com
echo   (Layerize Web 本体需先在 7860 跑着)
echo ================================================
cloudflared.exe tunnel --url http://localhost:7860 --no-autoupdate
pause
