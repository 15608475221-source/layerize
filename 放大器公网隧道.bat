@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo   放大器公网隧道 (cloudflared 快速隧道)
echo   注意: 每次重启,公网网址都会变!
echo   启动后看下面输出里的 https://xxx.trycloudflare.com
echo   (放大器本体需先在 7861 跑着)
echo ================================================
upscaler\tools\cloudflared.exe tunnel --url http://localhost:7861 --no-autoupdate
pause
