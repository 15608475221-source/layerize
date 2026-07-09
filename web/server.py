"""Layerize 本地 Web 服务:上传即分层,带进度 / 停止 / 历史。
启动: python web/server.py  (需 PYTHONPATH 指向 layerize 根目录)
"""
import os
import sys
import json
import time
import threading
import traceback

from flask import Flask, request, jsonify, send_from_directory, render_template, session, redirect

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from layerize import pipeline  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))
JOBS_DIR = os.path.join(BASE, "jobs")
HISTORY = os.path.join(BASE, "history.json")
ADMIN_FILE = os.path.join(BASE, "admin_token.txt")
ACCESS_FILE = os.path.join(BASE, "access_token.txt")
SECRET_FILE = os.path.join(BASE, "secret_key.txt")
os.makedirs(JOBS_DIR, exist_ok=True)


def _read(path, default=""):
    try:
        return open(path, encoding="utf-8").read().strip()
    except OSError:
        return default


def _access_token():
    return _read(ACCESS_FILE)


def _admin_token():
    try:
        return open(ADMIN_FILE, encoding="utf-8").read().strip()
    except OSError:
        return None

app = Flask(__name__, static_folder="static", template_folder="templates")
app.secret_key = _read(SECRET_FILE) or "layerize-dev-secret-please-set"

JOBS = {}  # id -> state dict
LOCK = threading.Lock()

_OPEN_PATHS = {"/login", "/api/login"}


@app.before_request
def _gate():
    """访问口令闸门:未登录只放行登录页与静态资源。"""
    if not _access_token():           # 没设口令 = 不启用闸门
        return
    p = request.path
    if p in _OPEN_PATHS or p.startswith("/static/"):
        return
    if not session.get("ok"):
        if p.startswith("/api/"):
            return jsonify({"error": "unauthorized"}), 401
        return redirect("/login")


@app.route("/login")
def login_page():
    return """<!doctype html><html lang=zh><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>Layerize · 验证</title>
<style>body{margin:0;height:100vh;display:grid;place-items:center;font-family:"Microsoft YaHei",system-ui;
background:radial-gradient(130% 100% at 75% -10%,#13193a,#0b1020 42%,#05060d);color:#e9edff}
.card{background:rgba(16,22,44,.6);border:1px solid rgba(120,140,220,.18);border-radius:20px;padding:38px 34px;
width:min(90vw,360px);backdrop-filter:blur(16px);box-shadow:0 18px 60px rgba(0,0,0,.5);text-align:center}
h1{font-size:26px;letter-spacing:.28em;margin:0 0 6px;background:linear-gradient(90deg,#46e0ff,#5b8cff,#9a6bff);
-webkit-background-clip:text;background-clip:text;color:transparent}
p{color:#8a92b8;font-size:13px;margin:0 0 22px}
input{width:100%;padding:12px 14px;border-radius:12px;border:1px solid rgba(120,140,220,.18);
background:rgba(10,16,36,.6);color:#e9edff;font-size:15px;outline:none;text-align:center;letter-spacing:.1em}
input:focus{border-color:#46e0ff}
button{width:100%;margin-top:14px;padding:12px;border:none;border-radius:12px;cursor:pointer;font-size:15px;
font-weight:600;color:#04122a;background:linear-gradient(90deg,#46e0ff,#5b8cff)}
.err{color:#ff6b88;font-size:12px;margin-top:10px;min-height:16px}</style></head><body>
<div class=card><h1>LAYERIZE</h1><p>请输入访问口令</p>
<input id=pwd type=password placeholder="访问口令" autofocus onkeydown="if(event.key=='Enter')go()">
<button onclick=go()>进入</button><div class=err id=err></div></div>
<script>async function go(){const r=await fetch('/api/login',{method:'POST',
headers:{'Content-Type':'application/x-www-form-urlencoded'},
body:'pwd='+encodeURIComponent(document.getElementById('pwd').value)});
if(r.ok){location.href='/';}else{document.getElementById('err').textContent='口令错误';}}</script>
</body></html>"""


@app.route("/api/login", methods=["POST"])
def login():
    if (request.form.get("pwd") or "").strip() == _access_token():
        session["ok"] = True
        session.permanent = True
        return jsonify({"ok": True})
    return jsonify({"error": "wrong"}), 403


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})


def _load_history():
    if os.path.exists(HISTORY):
        try:
            return json.load(open(HISTORY, encoding="utf-8"))
        except Exception:
            return []
    return []


def _save_history(items):
    json.dump(items, open(HISTORY, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def _run_job(job_id, in_path, out_dir, api_key=None, base_url=None, layers=None,
             prompts=None, models=None):
    st = JOBS[job_id]

    def on_progress(i, total, label):
        st["step"], st["total"], st["label"] = i, total, label
        st["percent"] = int(i * 100 / total)

    def should_cancel():
        return st.get("cancel", False)

    try:
        st["status"] = "running"
        res = pipeline.run(in_path, out_dir, on_progress=on_progress, should_cancel=should_cancel,
                           api_key=api_key, base_url=base_url, layers=layers,
                           prompts=prompts, models=models)
        st["status"] = "done"
        st["result"] = res
        st["percent"] = 100
        items = _load_history()
        items.insert(0, {
            "id": job_id, "name": st["name"], "created": st["created"],
            "status": "done", "diff": res.get("diff"), "cid": st.get("cid", ""),
        })
        _save_history(items[:500])
    except pipeline.Cancelled:
        st["status"] = "cancelled"
        st["label"] = "已停止"
    except Exception as e:  # noqa: BLE001
        st["status"] = "error"
        st["error"] = str(e)
        st["label"] = "出错: " + str(e)
        traceback.print_exc()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/start", methods=["POST"])
def start():
    f = request.files.get("image")
    if not f:
        return jsonify({"error": "no image"}), 400
    job_id = time.strftime("%Y%m%d-%H%M%S") + f"-{len(JOBS)}"
    out_dir = os.path.join(JOBS_DIR, job_id, "out")
    os.makedirs(out_dir, exist_ok=True)
    name = f.filename or "upload.png"
    in_path = os.path.join(JOBS_DIR, job_id, "input.png")
    f.save(in_path)
    # 每用户自己的 Key/base_url:只在内存里随任务用,不写进 JOBS/历史/日志
    api_key = (request.form.get("api_key") or "").strip() or None
    base_url = (request.form.get("base_url") or "").strip() or None
    layers_raw = (request.form.get("layers") or "").strip()
    layers = [s for s in layers_raw.split(",") if s] or None
    try:
        prompts = json.loads(request.form.get("prompts") or "{}")
    except Exception:
        prompts = {}
    try:
        models = json.loads(request.form.get("models") or "{}")
    except Exception:
        models = {}
    JOBS[job_id] = {
        "status": "queued", "step": 0, "total": 1, "percent": 0, "label": "排队中",
        "name": name, "created": time.strftime("%Y-%m-%d %H:%M:%S"), "cancel": False,
        "out_dir": out_dir, "cid": (request.form.get("cid") or "").strip(),
    }
    threading.Thread(target=_run_job,
                     args=(job_id, in_path, out_dir, api_key, base_url, layers, prompts, models),
                     daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/api/defaults")
def defaults():
    return jsonify(pipeline.get_defaults())


@app.route("/api/progress/<job_id>")
def progress(job_id):
    st = JOBS.get(job_id)
    if not st:
        return jsonify({"error": "not found"}), 404
    return jsonify({k: st.get(k) for k in
                    ("status", "step", "total", "percent", "label", "result", "error", "name", "created")})


@app.route("/api/stop/<job_id>", methods=["POST"])
def stop(job_id):
    st = JOBS.get(job_id)
    if not st:
        return jsonify({"error": "not found"}), 404
    st["cancel"] = True
    return jsonify({"ok": True})


@app.route("/api/history")
def history():
    items = _load_history()
    cid = (request.args.get("cid") or "").strip()
    admin = (request.args.get("admin") or "").strip()
    tok = _admin_token()
    is_admin = bool(tok) and admin == tok
    if is_admin:
        out = items  # 管理员:全部
    else:
        out = [it for it in items if it.get("cid", "") == cid] if cid else []
        # 仅"本地网址"(从 127.0.0.1/localhost 访问)额外可见 owner 记录;
        # 局域网 IP、隧道公网域名的 Host 都不同 → 看不到。
        host = (request.host or "").split(":")[0]
        if host in ("127.0.0.1", "localhost"):
            out = [it for it in items if it.get("cid", "") == "__owner__"] + out
    return jsonify({"items": out, "admin": is_admin})


@app.route("/api/history/delete/<job_id>", methods=["POST"])
def history_delete(job_id):
    cid = (request.form.get("cid") or request.args.get("cid") or "").strip()
    admin = (request.form.get("admin") or request.args.get("admin") or "").strip()
    tok = _admin_token()
    is_admin = bool(tok) and admin == tok
    items = _load_history()
    target = next((it for it in items if it.get("id") == job_id), None)
    if not target:
        return jsonify({"error": "not found"}), 404
    if not is_admin and target.get("cid", "") != cid:
        return jsonify({"error": "forbidden"}), 403
    _save_history([it for it in items if it.get("id") != job_id])
    import shutil
    d = os.path.join(JOBS_DIR, job_id)
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    JOBS.pop(job_id, None)
    return jsonify({"ok": True})


@app.route("/api/file/<job_id>/<path:fname>")
def file(job_id, fname):
    # 优先取内存任务的输出目录,否则按 job_id 拼
    st = JOBS.get(job_id)
    out_dir = st["out_dir"] if st else os.path.join(JOBS_DIR, job_id, "out")
    return send_from_directory(out_dir, fname)


if __name__ == "__main__":
    port = int(os.environ.get("LAYERIZE_PORT", "7860"))
    print(f"  Layerize Web 已启动: http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, threaded=True)
