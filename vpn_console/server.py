"""
雷火网关 VPN 手机控制台 - Flask 后端
端口: 7862
"""
import subprocess
import sys
import os
import re
import json
import socket

# 确保能找到 layerize 模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, send_from_directory, jsonify, request

app = Flask(__name__, static_folder="static", static_url_path="/static")
TAILSCALE = r"C:\Program Files\Tailscale\tailscale.exe"
FLAG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".vpn_state")


def run_tailscale(*args):
    """运行 tailscale 命令，返回 (stdout, stderr, exit_code)"""
    try:
        result = subprocess.run(
            [TAILSCALE] + list(args),
            capture_output=True, text=True, timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return result.stdout.strip(), result.stderr.strip(), result.returncode
    except Exception as e:
        return "", str(e), -1


def get_tailscale_ip():
    """获取 Tailscale IP"""
    stdout, _, code = run_tailscale("ip")
    if code == 0 and stdout:
        # 取第一个 IPv4 地址
        for line in stdout.splitlines():
            line = line.strip()
            if re.match(r'^\d+\.\d+\.\d+\.\d+$', line):
                return line
    return None


def get_status():
    """获取完整状态"""
    # 检查 tailscale 是否登录/在线
    stdout, stderr, code = run_tailscale("status")

    state = {
        "tailscale_running": False,
        "tailscale_ip": None,
        "exit_node_advertised": False,
        "local_ip": "10.241.13.211",
        "connected_to_leihuo": False,
        "switch_on": os.path.exists(FLAG_FILE),
    }

    # 检查 Tailscale 是否登录
    if "stopped" in (stdout + stderr).lower() or "NoState" in (stdout + stderr):
        state["tailscale_running"] = False
    elif code == 0 or "Tailscale" in stdout:
        state["tailscale_running"] = True
        ip = get_tailscale_ip()
        if ip:
            state["tailscale_ip"] = ip

    # 检查出口节点状态
    stdout2, _, _ = run_tailscale("status", "--json")
    if stdout2:
        try:
            data = json.loads(stdout2)
            # 检查自己是否在广告出口节点
            me = data.get("Self", {})
            if me.get("ExitNodeOption"):
                state["exit_node_advertised"] = True
        except:
            pass

    # 检查雷火网关连通性
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3)
        result = sock.connect_ex(("ai.leihuo.netease.com", 443))
        sock.close()
        state["connected_to_leihuo"] = (result == 0)
    except:
        pass

    return state


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/status")
def api_status():
    return jsonify(get_status())


@app.route("/api/toggle", methods=["POST"])
def api_toggle():
    """切换出口节点开关"""
    if os.path.exists(FLAG_FILE):
        # 关闭
        run_tailscale("up", "--advertise-exit-node=false")
        try:
            os.remove(FLAG_FILE)
        except:
            pass
    else:
        # 开启
        run_tailscale("up", "--advertise-exit-node", "--accept-routes")
        try:
            with open(FLAG_FILE, "w") as f:
                f.write("ON")
        except:
            pass

    return jsonify(get_status())


@app.route("/api/login")
def api_login():
    """登录 Tailscale"""
    # 这个会阻塞，不适合 API；改为启动后台登录
    subprocess.Popen(
        [TAILSCALE, "login"],
        creationflags=subprocess.CREATE_NO_WINDOW
    )
    return jsonify({"status": "login_started", "message": "请检查浏览器弹出的登录页面"})


@app.route("/static/<path:filename>")
def serve_static(filename):
    return send_from_directory(app.static_folder, filename)


@app.route("/manifest.json")
def serve_manifest():
    return send_from_directory(app.static_folder, "manifest.json")


@app.route("/sw.js")
def serve_sw():
    return send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript")


if __name__ == "__main__":
    port = int(os.environ.get("VPN_CONSOLE_PORT", 7862))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"

    if debug:
        app.run(host="0.0.0.0", port=port, debug=True)
    else:
        from waitress import serve
        print(f"[雷火VPN控制台] 启动于 http://0.0.0.0:{port}")
        serve(app, host="0.0.0.0", port=port, threads=4)
