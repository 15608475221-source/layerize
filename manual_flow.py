"""手动分层流程(固化版):对一张海报跑完整 7 步,输出分层 PSD + 各层 PNG。
用法: python manual_flow.py <输入图路径> <输出文件夹>
要点(均为本会话与用户共同确定):
  - 抠图用 gpt-image-2 images/edits, size=auto(保持原构图、不拉伸)
  - 每个抠图层:纯绿底→色键→去绿(despill)
  - 背景层:不抠透明,gpt 去前景+填充,取完整背景
  - 所有关键词都含「保留原有色彩」
  - 文件操作全用 python(中文名 PowerShell 有 bug)
"""
import sys, os, io, base64
import numpy as np
import cv2
import requests
from PIL import Image
from layerize.config import load_config
from layerize.psd import Layer, write_psd

IN = sys.argv[1] if len(sys.argv) > 1 else r"d:\Desktop\社区\延展\2\韩语2\画板 1 拷贝 5.png"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\Desktop\分层1"

cfg = load_config()
base = cfg.base_url.rstrip("/")
headers = {"Authorization": f"Bearer {cfg.api_key}"}
os.makedirs(OUT, exist_ok=True)

src = Image.open(IN).convert("RGB")
W, H = src.size
src.save(os.path.join(OUT, "原图.png"))
buf = io.BytesIO(); src.save(buf, format="PNG"); IMG = buf.getvalue()
print(f"[载入] {os.path.basename(IN)} {W}x{H} -> {OUT}")

COLOR = "【务必保留原有色彩:不得改变任何元素的颜色、材质、明暗、饱和度】。"

def gpt_edit(prompt):
    files = {"image": ("image.png", IMG, "image/png")}
    data = {"model": "gpt-image-2", "prompt": prompt, "n": "1", "size": "auto"}
    r = requests.post(base + "/images/edits", headers=headers, files=files, data=data, timeout=300)
    if r.status_code >= 400:
        raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
    g = Image.open(io.BytesIO(base64.b64decode(r.json()["data"][0]["b64_json"]))).convert("RGB")
    return np.asarray(g)

def fit(rgb, alpha=None):
    oh, ow = rgb.shape[:2]
    if abs(ow / oh - W / H) < 0.04:
        rgb2 = cv2.resize(rgb, (W, H), interpolation=cv2.INTER_LANCZOS4)
        a2 = cv2.resize(alpha, (W, H), interpolation=cv2.INTER_LINEAR) if alpha is not None else None
        return rgb2, a2
    s = min(W / ow, H / oh); nw, nh = int(ow * s), int(oh * s)
    x0, y0 = (W - nw) // 2, (H - nh) // 2
    cr = np.zeros((H, W, 3), np.uint8); cr[y0:y0+nh, x0:x0+nw] = cv2.resize(rgb, (nw, nh))
    ca = None
    if alpha is not None:
        ca = np.zeros((H, W), np.uint8); ca[y0:y0+nh, x0:x0+nw] = cv2.resize(alpha, (nw, nh))
    return cr, ca

def chroma_degreen(rgb):
    green = np.array([0, 255, 0], np.int16)
    dist = np.linalg.norm(rgb.astype(np.int16) - green, axis=2)
    a = (dist > 90).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    a = cv2.morphologyEx(a, cv2.MORPH_OPEN, k); a = cv2.morphologyEx(a, cv2.MORPH_CLOSE, k)
    a = cv2.GaussianBlur(a, (0, 0), 1.0)
    r, g, b = rgb[:, :, 0].astype(np.int16), rgb[:, :, 1].astype(np.int16), rgb[:, :, 2].astype(np.int16)
    # 残留绿转透明 + despill
    gp = (g > 110) & (g > r + 35) & (g > b + 35)
    a = np.where(gp, 0, a).astype(np.uint8)
    rbmax = np.maximum(r, b); spill = (g > rbmax) & (a > 0)
    g = np.where(spill, rbmax, g)
    return np.dstack([r, g, b, a]).clip(0, 255).astype(np.uint8)

def extract(name, what, opaque=False):
    print(f"  · 抠 {name} ...")
    if opaque:
        prompt = (f"{what} {COLOR} 保持与原图完全一致的构图、位置、大小,不放大/裁剪/拉伸/改长宽比。")
        rgb = gpt_edit(prompt)
        rgb, _ = fit(rgb)
        Image.fromarray(rgb).save(os.path.join(OUT, f"{name}.png"))
        print(f"    {name} (不透明背景)")
        return
    prompt = (f"{what} {COLOR} 保持与原图一致的构图,位置大小不变,不放大/裁剪/拉伸/改长宽比。"
              f"其余一切替换为 100% 纯绿色(RGB 0,255,0)纯色背景,不要阴影。")
    rgb = gpt_edit(prompt)
    rgb, _ = fit(rgb)
    rgba = chroma_degreen(rgb)
    Image.fromarray(rgba).save(os.path.join(OUT, f"{name}.png"))
    print(f"    {name} 占比 {round((rgba[:,:,3]>128).mean(),3)}")

extract("人物主体", "把这张海报里的主体人物抠出来,只要他在海报里原本那块区域;不要补成全身,只把压在他身上的文字/Logo/装饰去掉并按身体逻辑补好被遮挡处。")
extract("Logo", "把这张海报里所有的 logo、品牌标识、图标、徽标、水印符号全部抠出来(NBA标志、队标、角标等图形标识),不要普通文字。")
extract("标题", "把这张海报里所有的文字标题和副标题抠出来——只要文字(主标题、副标题、标语),不要任何 logo/图形标识/队标/符号。")
extract("辅助文字", "把这张海报里的小号辅助文字抠出来,其它小字/版权字,不要大标题。")
extract("装饰元素", "把这张海报里的装饰元素抠出来:点缀图形/线条/光斑/特效/纹样等装饰,不要主体人物、文字、logo、背景,保持原风格、原颜色。")
extract("背景", "把这张海报的背景单独保留:去掉主体人物、所有文字、所有 logo、所有装饰与速写插画,并按原图背景的颜色/纹理/图案/排版/光影逻辑无缝填充移除后的空缺,输出完整纯背景图,不要任何前景元素。", opaque=True)

# 去绿(保险再过一遍透明层)
for name in ["人物主体", "Logo", "标题", "辅助文字", "装饰元素"]:
    p = os.path.join(OUT, f"{name}.png")
    im = np.asarray(Image.open(p).convert("RGBA")).astype(np.int16)
    r, g, b, a = [im[:, :, i] for i in range(4)]
    gp = (g > 110) & (g > r + 35) & (g > b + 35); a = np.where(gp, 0, a)
    rbmax = np.maximum(r, b); g = np.where((g > rbmax) & (a > 0), rbmax, g)
    Image.fromarray(np.dstack([r, g, b, a]).clip(0, 255).astype(np.uint8)).save(p)

# 逐层对齐到原图位置(模板匹配求平移,仅当降低整体差异时采纳)
orig_rgb = np.asarray(src)
orig_gray = cv2.cvtColor(orig_rgb, cv2.COLOR_RGB2GRAY)
bg_rgb = np.asarray(Image.open(os.path.join(OUT, "背景.png")).convert("RGB")).astype(np.uint8)
tlayers = {n: np.asarray(Image.open(os.path.join(OUT, f"{n}.png")).convert("RGBA")).astype(np.uint8)
           for n in ["装饰元素", "人物主体", "辅助文字", "标题", "Logo"]}
MAXOFF = int(0.08 * max(W, H))

def _composite(lm):
    out = bg_rgb.astype(np.float32).copy()
    for n in ["装饰元素", "人物主体", "辅助文字", "标题", "Logo"]:
        l = lm[n].astype(np.float32); a = l[:, :, 3:4] / 255.0
        out = l[:, :, :3] * a + out * (1 - a)
    return out.clip(0, 255).astype(np.uint8)

def _diff(c):
    return float(np.abs(c.astype(int) - orig_rgb.astype(int)).mean()) / 255

def _best_offset(layer):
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
    try:
        res = cv2.matchTemplate(orig_gray, tmpl, cv2.TM_CCORR_NORMED, mask=mask)
        res[~np.isfinite(res)] = -1
        _, _, _, ml = cv2.minMaxLoc(res)
    except cv2.error:
        return 0, 0
    dx = max(-MAXOFF, min(MAXOFF, ml[0] - x)); dy = max(-MAXOFF, min(MAXOFF, ml[1] - y))
    return dx, dy

cur = _diff(_composite(tlayers))
for n in ["人物主体", "装饰元素", "标题", "辅助文字", "Logo"]:
    dx, dy = _best_offset(tlayers[n])
    if dx == 0 and dy == 0:
        continue
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    cand = dict(tlayers); cand[n] = cv2.warpAffine(tlayers[n], M, (W, H), borderValue=(0, 0, 0, 0))
    d = _diff(_composite(cand))
    if d < cur - 1e-4:
        tlayers[n] = cand[n]; cur = d
        Image.fromarray(tlayers[n]).save(os.path.join(OUT, f"{n}.png"))
        print(f"  对齐 {n}: ({dx},{dy}) diff->{round(d,4)}")
print(f"  对齐后 diff {round(cur,4)}")

# 合成 PSD(自上而下)
layers = [
    Layer("原图参考 Original", np.dstack([orig_rgb, np.full((H, W), 255, np.uint8)]), visible=False),
    Layer("Logo 标识", tlayers["Logo"]),
    Layer("标题 Title", tlayers["标题"]),
    Layer("辅助文字 SubText", tlayers["辅助文字"]),
    Layer("人物主体 Subject", tlayers["人物主体"]),
    Layer("装饰元素 Decoration", tlayers["装饰元素"]),
    Layer("背景 Background", np.dstack([bg_rgb, np.full((H, W), 255, np.uint8)])),
]
out_psd = os.path.join(OUT, "分层.psd")
write_psd(layers, (H, W), out_psd)
print(f"[完成] {out_psd}")
