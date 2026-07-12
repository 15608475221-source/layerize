"""
雷火VPN控制台 · 生产入口(waitress)
用法: python vpn_console/serve_prod.py
环境变量: VPN_CONSOLE_PORT(默认7862), VPN_CONSOLE_THREADS(默认4)
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vpn_console.server import app
from waitress import serve

port = int(os.environ.get("VPN_CONSOLE_PORT", 7862))
threads = int(os.environ.get("VPN_CONSOLE_THREADS", 4))

print(f"[雷火VPN控制台] 生产模式 http://0.0.0.0:{port}")
print(f"[雷火VPN控制台] 手机浏览器打开上述地址即可使用")
print(f"[雷火VPN控制台] 或访问 http://10.241.13.211:{port} (内网)")
serve(app, host="0.0.0.0", port=port, threads=threads)
