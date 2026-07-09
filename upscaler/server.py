"""图像高清放大器 · 本地 Web 应用。

上传一张图 → 调 Nano Banana Pro(gemini-3-pro-image, imageSize=4K)高清重绘放大
→ 输出 PNG。带进度 / 停止生成 / 历史记录。

启动:  python upscaler/server.py   (自带 sys.path,无需设 PYTHONPATH)
默认:  http://127.0.0.1:7861
Key:   从 layerize/.env 的 OPENAI_API_KEY 读,或前端填入(只在该任务内存里用)。
"""
import os
import sys
import io
import json
import time
import base64
import threading
import traceback

import requests
from PIL import Image
from flask import Flask, request, jsonify, send_from_directory, render_template

# 自带 sys.path 指向 layerize 仓库根,复用其 config / gemini base 推导
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from layerize.config import load_config            # noqa: E402
from layerize.gemini import gemini_base_from_openai  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))
JOBS_DIR = os.path.join(BASE, "jobs")
HISTORY = os.path.join(BASE, "history.json")
os.makedirs(JOBS_DIR, exist_ok=True)

app = Flask(__name__, static_folder="static", template_folder="templates")

JOBS = {}            # id -> state dict
LOCK = threading.Lock()

MODEL = "gemini-3-pro-image"   # Nano Banana Pro
SIZES = {"1K", "2K", "4K"}

# Nano Banana Pro 支持的宽高比档位
_RATIOS = {
    "1:1": 1.0, "2:3": 2 / 3, "3:2": 3 / 2, "3:4": 3 / 4, "4:3": 4 / 3,
    "4:5": 4 / 5, "5:4": 5 / 4, "9:16": 9 / 16, "16:9": 16 / 9, "21:9": 21 / 9,
}

_PROMPT = (
    "Upscale and enhance this exact image to the highest possible resolution. "
    "Reproduce it FAITHFULLY: identical composition, subject, framing, colors, "
    "lighting, and any text or logos — but render it crisp, clean and ultra-detailed, "
    "with sharp edges, fine texture and no blur, noise or compression artifacts. "
    "Do NOT add, remove, move, restyle or reinterpret any element. Pure high-fidelity "
    "upscaling only."
)


def _nearest_ratio(w, h):
    ar = w / h
    return min(_RATIOS, key=lambda k: abs(_RATIOS[k] - ar))


def _load_history():
    if os.path.exists(HISTORY):
        try:
            return json.load(open(HISTORY, encoding="utf-8"))
        except Exception:
            return []
    return []


def _save_history(items):
    json.dump(items, open(HISTORY, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def _password():
    """访问口令:优先环境变量 UPSCALER_PASSWORD,否则读 upscaler/password.txt。
    都没有则不启用门禁(本机/内网自用)。"""
    p = os.environ.get("UPSCALER_PASSWORD")
    if p and p.strip():
        return p.strip()
    try:
        v = open(os.path.join(BASE, "password.txt"), encoding="utf-8-sig").read().strip()
        return v or None
    except OSError:
        return None


@app.before_request
def _gate():
    pw = _password()
    if not pw:
        return  # 未设口令 = 不启用门禁
    path = request.path
    if path == "/" or path.startswith("/static/") or path == "/api/login":
        return
    if path.startswith("/api/"):
        given = (request.headers.get("X-Access")
                 or request.args.get("k")
                 or request.form.get("pw") or "")
        if given != pw:
            return jsonify({"error": "unauthorized"}), 401


def _upscale(job_id, in_path, out_dir, size, api_key, base_url):
    """单次 generateContent 调用做 4K 高清放大。用 Session 以便外部 stop 中断。"""
    st = JOBS[job_id]
    try:
        st["status"] = "running"; st["label"] = "读取图片…"; st["percent"] = 5

        cfg = load_config(api_key=api_key, base_url=base_url)
        if not cfg.is_ready:
            raise RuntimeError("未配置 API Key(请在界面填入,或 layerize/.env 设 OPENAI_API_KEY)")

        src = Image.open(in_path).convert("RGB")
        w, h = src.size
        st["in_w"], st["in_h"] = w, h
        src.save(os.path.join(out_dir, "orig.png"), format="PNG")  # 放大前原图,供前端对比
        ratio = _nearest_ratio(w, h)

        buf = io.BytesIO(); src.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode()

        gbase = gemini_base_from_openai(cfg.base_url)
        url = f"{gbase.rstrip('/')}/models/{MODEL}:generateContent"
        body = {
            "contents": [{"parts": [
                {"text": _PROMPT},
                {"inline_data": {"mime_type": "image/png", "data": b64}},
            ]}],
            "generationConfig": {
                "responseModalities": ["IMAGE"],
                "imageConfig": {"aspectRatio": ratio, "imageSize": size},
            },
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.api_key}",
            "x-goog-api-key": cfg.api_key,
        }

        if st.get("cancel"):
            raise _Cancelled()

        st["label"] = f"AI 高清放大中（{size}）…"; st["percent"] = 35
        sess = requests.Session()
        st["session"] = sess
        # 把阻塞请求放进子线程,主线程轮询 cancel -> 停止可即时响应
        # (网关端生成无法真正叫停,这里的策略是:点停止即放弃等待、丢弃结果)
        holder = {}

        def _do():
            try:
                holder["r"] = sess.post(url, json=body, headers=headers, timeout=600)
            except Exception as ex:  # noqa: BLE001
                holder["err"] = ex

        worker = threading.Thread(target=_do, daemon=True)
        worker.start()
        while worker.is_alive():
            if st.get("cancel"):
                try:
                    sess.close()
                except Exception:
                    pass
                raise _Cancelled()
            worker.join(0.3)
        if st.get("cancel"):
            raise _Cancelled()
        if "err" in holder:
            raise holder["err"]
        r = holder["r"]
        if r.status_code >= 400:
            raise RuntimeError(f"网关返回 {r.status_code}: {r.text[:300]}")

        st["label"] = "解析结果…"; st["percent"] = 80
        data = r.json()
        cands = data.get("candidates") or []
        if not cands:
            fb = data.get("promptFeedback") or data.get("error") or data
            raise RuntimeError("模型无候选返回(可能被拦截): " + str(fb)[:300])
        cand = cands[0]
        parts = (cand.get("content") or {}).get("parts") or []
        img_bytes = None
        for part in parts:
            inline = part.get("inline_data") or part.get("inlineData")
            if inline and inline.get("data"):
                img_bytes = base64.b64decode(inline["data"]); break
        if img_bytes is None:
            reason = cand.get("finishReason") or "未知"
            ru = str(reason).upper()
            if "PROHIBITED" in ru or "RECITATION" in ru or "COPYRIGHT" in ru:
                raise RuntimeError("该图为版权，无法生成")
            if "SAFETY" in ru:
                raise RuntimeError("该图触发内容安全，无法生成")
            txt = " ".join(p.get("text", "") for p in parts).strip()
            extra = ("；模型说: " + txt[:200]) if txt else ""
            raise RuntimeError(f"模型未返回图像(finishReason={reason}){extra}")

        out = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        ow, oh = out.size
        out_path = os.path.join(out_dir, "out.png")
        out.save(out_path, format="PNG")
        # 历史缩略图(长边 480),省流量
        thumb = out.copy(); thumb.thumbnail((480, 480), Image.LANCZOS)
        thumb.save(os.path.join(out_dir, "thumb.png"), format="PNG")

        st["out_w"], st["out_h"] = ow, oh
        st["status"] = "done"; st["percent"] = 100; st["label"] = "完成"

        items = _load_history()
        items.insert(0, {
            "id": job_id, "name": st["name"], "created": st["created"],
            "status": "done", "size": size,
            "in_w": w, "in_h": h, "out_w": ow, "out_h": oh,
            "cid": st.get("cid", ""),
        })
        _save_history(items[:500])
    except _Cancelled:
        st["status"] = "cancelled"; st["label"] = "已停止"
    except Exception as e:  # noqa: BLE001
        st["status"] = "error"; st["error"] = str(e); st["label"] = "出错: " + str(e)
        traceback.print_exc()
    finally:
        sess = st.pop("session", None)
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass


class _Cancelled(Exception):
    pass


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/login", methods=["POST"])
def login():
    pw = _password()
    given = (request.form.get("password") or "").strip()
    if not pw or given == pw:
        return jsonify({"ok": True})
    return jsonify({"ok": False}), 401


@app.route("/api/start", methods=["POST"])
def start():
    f = request.files.get("image")
    if not f:
        return jsonify({"error": "no image"}), 400
    size = (request.form.get("size") or "4K").strip().upper()
    if size not in SIZES:
        size = "4K"
    job_id = time.strftime("%Y%m%d-%H%M%S") + f"-{len(JOBS)}"
    out_dir = os.path.join(JOBS_DIR, job_id, "out")
    os.makedirs(out_dir, exist_ok=True)
    name = f.filename or "upload.png"
    in_path = os.path.join(JOBS_DIR, job_id, "input.png")
    f.save(in_path)
    api_key = (request.form.get("api_key") or "").strip() or None
    base_url = (request.form.get("base_url") or "").strip() or None
    JOBS[job_id] = {
        "status": "queued", "percent": 0, "label": "排队中", "name": name,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"), "cancel": False,
        "out_dir": out_dir, "size": size, "cid": (request.form.get("cid") or "").strip(),
    }
    threading.Thread(target=_upscale,
                     args=(job_id, in_path, out_dir, size, api_key, base_url),
                     daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/api/progress/<job_id>")
def progress(job_id):
    st = JOBS.get(job_id)
    if not st:
        return jsonify({"error": "not found"}), 404
    return jsonify({k: st.get(k) for k in
                    ("status", "percent", "label", "error", "name", "created",
                     "size", "in_w", "in_h", "out_w", "out_h")})


@app.route("/api/stop/<job_id>", methods=["POST"])
def stop(job_id):
    st = JOBS.get(job_id)
    if not st:
        return jsonify({"error": "not found"}), 404
    st["cancel"] = True
    sess = st.get("session")
    if sess is not None:
        try:
            sess.close()   # 中断进行中的 HTTP 请求
        except Exception:
            pass
    return jsonify({"ok": True})


@app.route("/api/history")
def history():
    items = _load_history()
    cid = (request.args.get("cid") or "").strip()
    out = [it for it in items if it.get("cid", "") == cid] if cid else items
    return jsonify({"items": out})


@app.route("/api/history/delete/<job_id>", methods=["POST"])
def history_delete(job_id):
    cid = (request.form.get("cid") or request.args.get("cid") or "").strip()
    items = _load_history()
    target = next((it for it in items if it.get("id") == job_id), None)
    if not target:
        return jsonify({"error": "not found"}), 404
    if cid and target.get("cid", "") != cid:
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
    st = JOBS.get(job_id)
    out_dir = st["out_dir"] if st else os.path.join(JOBS_DIR, job_id, "out")
    return send_from_directory(out_dir, fname)


if __name__ == "__main__":
    port = int(os.environ.get("UPSCALER_PORT", "7861"))
    print(f"  图像高清放大器 已启动: http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, threaded=True)
