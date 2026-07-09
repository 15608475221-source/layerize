"""生产部署入口:用 waitress 跑 Flask 应用,监听 0.0.0.0 供局域网/内网访问。
启动: python serve_prod.py   (或双击 部署上线.bat)
环境变量:LAYERIZE_PORT(默认 7860)、LAYERIZE_THREADS(默认 8)
"""
import os
import sys
import socket

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 自带路径,免设 PYTHONPATH

from waitress import serve

from web.server import app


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
    port = int(os.environ.get("LAYERIZE_PORT", "7860"))
    threads = int(os.environ.get("LAYERIZE_THREADS", "8"))
    ip = lan_ip()
    print("=" * 56)
    print("  Layerize 已上线(生产模式 / waitress)")
    print(f"  本机访问 : http://127.0.0.1:{port}")
    print(f"  内网访问 : http://{ip}:{port}   ← 把这个发给同事")
    print(f"  并发线程 : {threads}")
    print("  停止: Ctrl+C")
    print("=" * 56)
    serve(app, host="0.0.0.0", port=port, threads=threads)
