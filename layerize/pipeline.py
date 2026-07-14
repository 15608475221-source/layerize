"""可复用的分层流水线(供 CLI 与 Web 服务调用)。

run(input_path, out_dir, on_progress, should_cancel, keep_color) 跑完整流程:
  人物主体/Logo/标题/辅助文字/装饰插画(gpt-image-2 抠图+色键+去绿)→ 背景 → 逐层对齐 → 合成 PSD。
on_progress(i, total, label) 上报进度;should_cancel() 返回 True 则中止。
"""
from __future__ import annotations

import base64
import io
import os
import time

import numpy as np
import cv2
import requests
from PIL import Image

from .config import load_config
from .psd import Layer, write_psd


class Cancelled(Exception):
    pass


COLOR = "【务必保留原有色彩:不得改变任何元素的颜色、材质、明暗、饱和度】。"

# (key, 中文名, 是否不透明背景, what 描述)
SPEC = [
    ("人物主体", False, "把这张海报里的主体人物抠出来,只要他在海报里原本那块区域;不要补成全身,只把压在他身上的文字/Logo/装饰去掉并按身体逻辑补好被遮挡处。"),
    ("Logo", False, "把这张海报里所有的 logo、品牌标识、图标、徽标、水印符号全部抠出来(NBA标志、队标、角标等图形标识),不要普通文字。"),
    ("标题", False, "把这张海报里所有的文字标题和副标题抠出来——只要文字(主标题、副标题、标语),不要任何 logo/图形标识/队标/符号。"),
    ("辅助文字", False, "把这张海报里的小号辅助文字抠出来,其它小字/版权字,不要大标题。"),
    ("装饰元素", False, "把这张海报里的装饰元素抠出来:点缀图形/线条/光斑/特效/纹样等装饰,不要主体人物、文字、logo、背景,保持原风格、原颜色。"),
    ("背景", True, "把这张海报的背景单独保留:去掉主体人物、所有文字、所有 logo、所有装饰元素,并按原图背景的颜色/纹理/图案/排版/光影逻辑无缝填充移除后的空缺,输出完整纯背景图,不要任何前景元素。"),
]

# 合成顺序(自上而下)与图层显示名
STACK = [
    ("Logo", "Logo 标识"),
    ("标题", "标题 Title"),
    ("辅助文字", "辅助文字 SubText"),
    ("人物主体", "人物主体 Subject"),
    ("装饰元素", "装饰元素 Decoration"),
]
TRANSPARENT = ["装饰元素", "人物主体", "辅助文字", "标题", "Logo"]  # 合成时自下而上


def _gpt_edit(img_bytes, prompt, cfg, model=None):
    base = cfg.base_url.rstrip("/")
    files = {"image": ("image.png", img_bytes, "image/png")}
    data = {"model": model or cfg.model or "gpt-image-2", "prompt": prompt, "n": "1", "size": "auto"}
    r = requests.post(base + "/images/edits", headers={"Authorization": f"Bearer {cfg.api_key}"},
                      files=files, data=data, timeout=300)
    if r.status_code >= 400:
        raise RuntimeError(f"gpt-image-2 {r.status_code}: {r.text[:200]}")
    g = Image.open(io.BytesIO(base64.b64decode(r.json()["data"][0]["b64_json"]))).convert("RGB")
    return np.asarray(g)


def _doubao_edit(img_bytes, prompt, cfg, model=None):
    base = cfg.base_url.rstrip("/")
    files = {"image": ("image.png", img_bytes, "image/png")}
    data = {"model": model or "doubao-seedance-2-0-260128", "prompt": prompt, "n": "1", "size": "auto"}
    r = requests.post(base + "/v1/video/generations", headers={"Authorization": f"Bearer {cfg.api_key}"},
                      files=files, data=data, timeout=300)
    if r.status_code >= 400:
        raise RuntimeError(f"doubao-seedance {r.status_code}: {r.text[:200]}")
    g = Image.open(io.BytesIO(base64.b64decode(r.json()["data"][0]["b64_json"]))).convert("RGB")
    return np.asarray(g)


_RATIOS = {"1:1": 1.0, "3:4": 0.75, "4:3": 4/3, "2:3": 2/3, "3:2": 1.5, "9:16": 0.5625, "16:9": 16/9}


def _nearest_ratio(W, H):
    ar = W / H
    return min(_RATIOS, key=lambda k: abs(_RATIOS[k] - ar))


def get_defaults():
    """供前端预填:每层 key / 默认提示词 / 是否背景。"""
    return [{"key": k, "what": w, "opaque": o} for (k, o, w) in SPEC]



def _fit(rgb, W, H, alpha=None):
    oh, ow = rgb.shape[:2]
    if abs(ow / oh - W / H) < 0.04:
        r = cv2.resize(rgb, (W, H), interpolation=cv2.INTER_LANCZOS4)
        a = cv2.resize(alpha, (W, H), interpolation=cv2.INTER_LINEAR) if alpha is not None else None
        return r, a
    s = min(W / ow, H / oh); nw, nh = int(ow * s), int(oh * s)
    x0, y0 = (W - nw) // 2, (H - nh) // 2
    cr = np.zeros((H, W, 3), np.uint8); cr[y0:y0+nh, x0:x0+nw] = cv2.resize(rgb, (nw, nh))
    ca = None
    if alpha is not None:
        ca = np.zeros((H, W), np.uint8); ca[y0:y0+nh, x0:x0+nw] = cv2.resize(alpha, (nw, nh))
    return cr, ca


def _chroma_degreen(rgb):
    green = np.array([0, 255, 0], np.int16)
    dist = np.linalg.norm(rgb.astype(np.int16) - green, axis=2)
    a = (dist > 90).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    a = cv2.morphologyEx(a, cv2.MORPH_OPEN, k); a = cv2.morphologyEx(a, cv2.MORPH_CLOSE, k)
    a = cv2.GaussianBlur(a, (0, 0), 1.0)
    r, g, b = (rgb[:, :, i].astype(np.int16) for i in range(3))
    gp = (g > 110) & (g > r + 35) & (g > b + 35)
    a = np.where(gp, 0, a).astype(np.uint8)
    rbmax = np.maximum(r, b); g = np.where((g > rbmax) & (a > 0), rbmax, g)
    return np.dstack([r, g, b, a]).clip(0, 255).astype(np.uint8)


def _best_offset(layer, orig_gray, W, H):
    binm = (layer[:, :, 3] > 128).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(binm, 8)
    if n <= 1:
        return 0, 0
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, w, h = stats[i, 0], stats[i, 1], stats[i, 2], stats[i, 3]
    if w < 20 or h < 20 or w >= W or h >= H:
        return 0, 0
    tmpl = cv2.cvtColor(layer[y:y+h, x:x+w, :3], cv2.COLOR_RGB2GRAY)
    mask = (lab[y:y+h, x:x+w] == i).astype(np.uint8) * 255
    moff = int(0.08 * max(W, H))
    try:
        res = cv2.matchTemplate(orig_gray, tmpl, cv2.TM_CCORR_NORMED, mask=mask)
        res[~np.isfinite(res)] = -1
        _, _, _, ml = cv2.minMaxLoc(res)
    except cv2.error:
        return 0, 0
    return max(-moff, min(moff, ml[0] - x)), max(-moff, min(moff, ml[1] - y))


def run(input_path, out_dir, on_progress=None, should_cancel=None, keep_color=True,
        api_key=None, base_url=None, layers=None, prompts=None, models=None):
    def prog(i, total, label):
        if on_progress:
            on_progress(i, total, label)

    def ck():
        if should_cancel and should_cancel():
            raise Cancelled()

    cfg = load_config(api_key=api_key, base_url=base_url)
    if not cfg.is_ready:
        raise RuntimeError("未配置 API Key(请在界面填入,或服务器 .env 设置 OPENAI_API_KEY)")
    os.makedirs(out_dir, exist_ok=True)

    all_keys = [s[0] for s in SPEC]
    selected = [k for k in all_keys if (layers is None or k in layers)]
    if not selected:
        selected = all_keys
    specs = [s for s in SPEC if s[0] in selected]
    sel_transparent = [n for n in TRANSPARENT if n in selected]

    total = len(specs) + 3  # 抠图各类 + 去绿 + 对齐 + 合成
    step = 0

    src = Image.open(input_path).convert("RGB")
    W, H = src.size
    src.save(os.path.join(out_dir, "原图.png"))
    buf = io.BytesIO(); src.save(buf, format="PNG"); IMG = buf.getvalue()

    color = (" " + COLOR) if keep_color else ""
    prompts = prompts or {}
    models = models or {}
    orig_rgb_full = np.asarray(src)
    from . import gemini as _gem
    gbase = _gem.gemini_base_from_openai(cfg.base_url)
    ratio = _nearest_ratio(W, H)

    for name, opaque, what in specs:
        ck()
        step += 1; prog(step, total, f"抠取「{name}」")
        what_text = (prompts.get(name) or "").strip() or what
        model = (models.get(name) or "").strip() or "gpt-image-2"
        if opaque:
            prompt = f"{what_text}{color} 保持与原图完全一致的构图、位置、大小,不放大/裁剪/拉伸/改长宽比。"
        else:
            prompt = (f"{what_text}{color} 保持与原图一致的构图,位置大小不变,不放大/裁剪/拉伸/改长宽比。"
                      f"其余一切替换为 100% 纯绿色(RGB 0,255,0)纯色背景,不要阴影。")

        def _call():
            if model.startswith("gemini"):
                g = _gem.generate_image(orig_rgb_full, prompt, base_url=gbase, api_key=cfg.api_key,
                                        model=model, aspect_ratio=ratio)
                return g[:, :, :3] if (g.ndim == 3 and g.shape[2] == 4) else g
            if model.startswith("doubao"):
                return _doubao_edit(IMG, prompt, cfg, model=model)
            return _gpt_edit(IMG, prompt, cfg, model=model)

        # 超时/网络/网关5xx 自动重试,重试间响应"停止"
        last_err = None
        rgb = None
        for attempt_i in range(3):
            ck()
            try:
                rgb = _call()
                break
            except requests.exceptions.RequestException as e:
                last_err = e
            except RuntimeError as e:
                last_err = e
                if " 5" not in f" {e}":  # 仅 5xx 之类才重试,4xx(如鉴权/参数)不重试
                    raise
            prog(step, total, f"「{name}」网关超时,重试 {attempt_i + 1}/2 …")
            time.sleep(3 * (attempt_i + 1))
        if rgb is None:
            raise RuntimeError(f"「{name}」多次重试仍失败:{last_err}")

        rgb, _ = _fit(rgb, W, H)
        if opaque:
            Image.fromarray(rgb).save(os.path.join(out_dir, f"{name}.png"))
        else:
            Image.fromarray(_chroma_degreen(rgb)).save(os.path.join(out_dir, f"{name}.png"))

    ck()
    step += 1; prog(step, total, "去绿处理")
    for name in sel_transparent:
        p = os.path.join(out_dir, f"{name}.png")
        im = np.asarray(Image.open(p).convert("RGBA")).astype(np.int16)
        r, g, b, a = (im[:, :, i] for i in range(4))
        gp = (g > 110) & (g > r + 35) & (g > b + 35); a = np.where(gp, 0, a)
        rbmax = np.maximum(r, b); g = np.where((g > rbmax) & (a > 0), rbmax, g)
        Image.fromarray(np.dstack([r, g, b, a]).clip(0, 255).astype(np.uint8)).save(p)

    ck()
    step += 1; prog(step, total, "逐层对齐到原图")
    orig_rgb = np.asarray(src)
    orig_gray = cv2.cvtColor(orig_rgb, cv2.COLOR_RGB2GRAY)
    has_bg = "背景" in selected
    # 对齐基准:有背景就用背景,否则用原图(仅用于估计平移,不影响最终拼合)
    base = (np.asarray(Image.open(os.path.join(out_dir, "背景.png")).convert("RGB")).astype(np.uint8)
            if has_bg else orig_rgb.copy())
    tl = {n: np.asarray(Image.open(os.path.join(out_dir, f"{n}.png")).convert("RGBA")).astype(np.uint8)
          for n in sel_transparent}

    def comp(m):
        out = base.astype(np.float32).copy()
        for n in sel_transparent:
            l = m[n].astype(np.float32); al = l[:, :, 3:4] / 255.0
            out = l[:, :, :3] * al + out * (1 - al)
        return out.clip(0, 255).astype(np.uint8)

    def diff(c):
        return float(np.abs(c.astype(int) - orig_rgb.astype(int)).mean()) / 255

    cur = diff(comp(tl)) if sel_transparent else 0.0
    for n in [k for k in ["人物主体", "装饰元素", "标题", "辅助文字", "Logo"] if k in sel_transparent]:
        dx, dy = _best_offset(tl[n], orig_gray, W, H)
        if dx == 0 and dy == 0:
            continue
        M = np.float32([[1, 0, dx], [0, 1, dy]])
        cand = dict(tl); cand[n] = cv2.warpAffine(tl[n], M, (W, H), borderValue=(0, 0, 0, 0))
        d = diff(comp(cand))
        if d < cur - 1e-4:
            tl[n] = cand[n]; cur = d
            Image.fromarray(tl[n]).save(os.path.join(out_dir, f"{n}.png"))

    ck()
    step += 1; prog(step, total, "合成分层 PSD")
    if sel_transparent:
        Image.fromarray(comp(tl)).save(os.path.join(out_dir, "_预览.png"))
    elif has_bg:
        Image.open(os.path.join(out_dir, "背景.png")).convert("RGB").save(os.path.join(out_dir, "_预览.png"))
    layers_out = [Layer("原图参考 Original", np.dstack([orig_rgb, np.full((H, W), 255, np.uint8)]), visible=False)]
    for key, disp in STACK:
        if key in tl:
            layers_out.append(Layer(disp, tl[key]))
    if has_bg:
        bg_rgb = np.asarray(Image.open(os.path.join(out_dir, "背景.png")).convert("RGB")).astype(np.uint8)
        layers_out.append(Layer("背景 Background", np.dstack([bg_rgb, np.full((H, W), 255, np.uint8)])))
    psd_path = os.path.join(out_dir, "分层.psd")
    write_psd(layers_out, (H, W), psd_path)

    prog(total, total, "完成")
    return {"psd": psd_path, "preview": os.path.join(out_dir, "_预览.png"),
            "layers": [f"{n}.png" for n in selected], "diff": round(cur, 4),
            "width": W, "height": H}
