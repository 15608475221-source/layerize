@echo off
chcp 65001 >nul
title 雷火VPN控制台
cd /d "C:\Users\dengqile\layerize"
echo ============================================
echo     雷火 VPN 手机控制台
echo     http://127.0.0.1:7862
echo ============================================
echo.
python vpn_console\serve_prod.py
pause
