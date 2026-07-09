"""生产部署入口:用 waitress 跑放大器 Flask 应用,监听 0.0.0.0 供内网访问。
启动: python upscaler/serve_prod.py   (或双击 部署放大器.bat / 放大器后台启动.vbs)
环境变量:UPSCALER_PORT(默认 7861)、UPSCALER_THREADS(默认 8)
"""
import os
import sys
import socket

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)   # 自带路径,免设 PYTHONPATH

from waitress import serve          # noqa: E402
from upscaler.server import app     # noqa: E402


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


if __name__ == "__main__":
    port = int(os.environ.get("UPSCALER_PORT", "7861"))
    threads = int(os.environ.get("UPSCALER_THREADS", "8"))
    ip = lan_ip()
    print("=" * 56)
    print("  图像高清放大器 已上线(生产模式 / waitress)")
    print(f"  本机访问 : http://127.0.0.1:{port}")
    print(f"  内网访问 : http://{ip}:{port}   ← 把这个发给同事")
    print(f"  并发线程 : {threads}")
    print("  停止: Ctrl+C")
    print("=" * 56)
    serve(app, host="0.0.0.0", port=port, threads=threads)
