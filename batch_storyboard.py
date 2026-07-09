r"""
batch storyboard gen - 29 shots -> Desktop\分镜
gpt-image-2 images/generations, 9:16 portrait 1024x1536
usage: python batch_storyboard.py
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import time
import traceback
from pathlib import Path

# fix gbk console on windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import requests
from PIL import Image

# ---------- config ----------
from layerize.config import load_config

_cfg = load_config()
BASE_URL = _cfg.base_url or "https://ai.leihuo.netease.com/v1"
API_KEY = _cfg.api_key or ""
MODEL = _cfg.model or "gpt-image-2"
SIZE = "1024x1536"  # portrait 9:16
OUT_DIR = Path(os.environ["USERPROFILE"]) / "Desktop" / "分镜"

# 3 张参考图（视觉风格锚点，可选拼入第一个请求的 prompt）
REF_IMAGES = [
    r"d:\llqxz\UGC.library\images\MRAO94GQB0VOP.info\Clipboard - 2026-07-07 21.15.31.png",
    r"d:\llqxz\UGC.library\images\MRAP2JNEP382U.info\Clipboard - 2026-07-07 21.38.24.png",
    r"d:\llqxz\UGC.library\images\MRAP2PW12RNH7.info\Clipboard - 2026-07-07 21.38.32.png",
]

# ---------- 29 个镜头 ----------
SHOTS: list[dict] = [
    {"id": 1, "name": "空镜建立",
     "prompt": "High-end vintage wooden bakery, empty shot, front wide-angle symmetrical composition, "
               "log beam ceiling with thick wooden crossbeams, glass bread display cabinet, "
               "central marble workbench, wooden counter, open back kitchen with stainless steel "
               "double-deck oven, espresso coffee machine, wooden shelves, rattan bread baskets, "
               "baguettes, toast loaves, croissants, European breads, sweet buns neatly arranged, "
               "warm yellow ambient lighting, quiet and premium atmosphere, no people, "
               "lifestyle advertising quality, cinematic lighting, photorealistic, 9:16 vertical"},
    {"id": 2, "name": "镜头穿过面包柜",
     "prompt": "First-person POV pushing through a high-end wooden bakery, foreground blurred glass "
               "bread display cabinet with baguettes, croissants, rattan bread baskets out of focus, "
               "camera pushes toward the open kitchen direction, central marble workbench gradually "
               "coming into focus, warm yellow lighting, slight motion blur, real commercial film "
               "push-in feeling, foreground occlusion, strong spatial depth, photorealistic, 9:16 vertical"},
    {"id": 3, "name": "揭示黄毛体育生",
     "prompt": "Camera pushes past foreground blurred bread display cabinet and wooden shelves, "
               "reveal shot behind the central marble workbench reveals a blonde athletic teenager boy, "
               "Asian male, around 18 years old, bright yellow slightly curly messy hair, "
               "delinquent handsome rogue vibe, wearing loose sleeveless sports tank top, "
               "street basketball shorts, wristbands, sneakers, chain necklace, slouching posture, "
               "one hand casually resting on the workbench, cocky smirk, defiant eyes, "
               "strong contrast between the premium quiet bakery and the unrefined blonde jock, "
               "slight low angle, medium shot, 35mm commercial lens feel, photorealistic, 9:16 vertical"},
    {"id": 4, "name": "黄毛表情特写",
     "prompt": "Blonde athletic teenager boy facial close-up, bright yellow slightly curly messy hair, "
               "defiant sharp eyes, cocky smirk, slight eyebrow raise, impatient yet confident expression, "
               "delinquent handsome rogue vibe, background is premium wooden bakery with warm bokeh blur, "
               "glass display cabinet and oven golden glow softly blurred behind, "
               "85mm portrait lens feel, shallow depth of field, cinematic expression close-up, "
               "photorealistic, 9:16 vertical"},
    {"id": 5, "name": "敷衍倒面粉",
     "prompt": "Top-down handheld POV hand close-up, blonde athletic teenager casually dumping flour "
               "into a mixing bowl with one hand, flour spilling over the bowl edge, "
               "central marble workbench slightly messy, other hand lazily holding the bowl rim, "
               "wristband clearly visible on wrist, rough and careless motion, unprofessional, "
               "half-hearted baking attempt, warm blurred wooden bakery background, "
               "slight handheld camera shake feel, commercial fast-cut vibe, photorealistic, 9:16 vertical"},
    {"id": 6, "name": "胡乱搅拌面团",
     "prompt": "Extreme close-up of mixing bowl, half-wet half-dry dough being chaotically stirred "
               "by one hand, flour dust flying in the air, dough sticking to fingers, "
               "unprofessional messy motion, wristband appearing at edge of frame, "
               "scattered flour on central marble workbench, blurred background, "
               "fast-cut commercial lens, slight motion blur, high-detail macro, photorealistic, 9:16 vertical"},
    {"id": 7, "name": "第一人称看自己乱揉面",
     "prompt": "First-person POV shot, blonde athletic teenager looking down at his own careless kneading, "
               "both hands and mixing bowl in the lower frame, flour scattered messily, "
               "dough being chaotically stirred, ahead is the high-end wooden bakery back kitchen with "
               "stainless steel ovens and central marble workbench, slight wide-angle, "
               "subjective POV, half-hearted motion, slight motion blur, photorealistic, 9:16 vertical"},
    {"id": 8, "name": "四个烤箱叮叮叮叮",
     "prompt": "Four stainless steel ovens front close-up, symmetrically arranged, "
               "oven interiors lighting up one by one with golden yellow glow, "
               "glass doors reflecting warm light, like four consecutive 'ding ding ding ding' sounds, "
               "fine flour dust floating in the air, golden light illuminating the dust particles, "
               "commercial trigger shot, stable composition, photorealistic, 9:16 vertical"},
    {"id": 9, "name": "面粉被叮声震起",
     "prompt": "Super macro close-up of flour on central marble workbench, "
               "tiny white flour particles being vibrated by the oven ding sound waves, "
               "gently bouncing up from the table surface, golden oven light shining from side-back, "
               "dust particles floating in the air, time-freeze feeling, sound visualization, "
               "slow-motion freeze frame, cinematic macro detail, photorealistic, 9:16 vertical"},
    {"id": 10, "name": "黄毛停手抬眼",
     "prompt": "Medium close-up shot, blonde athletic teenager standing at central marble workbench, "
               "hands covered in flour, the chaotic stirring motion suddenly stopped, "
               "one hand suspended above the mixing bowl, flour dust floating in the air, "
               "background four ovens glowing golden, the boy slowly lifts his eyes, "
               "expression shifting from carefree to serious, time-freeze feeling, "
               "commercial transition moment, photorealistic, 9:16 vertical"},
    {"id": 11, "name": "眼神切换",
     "prompt": "Extreme close-up of blonde athletic teenager's eyes, "
               "bright yellow hair edges rim-lit by warm golden oven light, "
               "the originally impatient gaze gradually becomes calm, focused, earnest, "
               "pupils reflecting the four golden oven lights, rest of face slightly out of focus, "
               "strong character transformation moment, cinematic eye close-up, photorealistic, 9:16 vertical"},
    {"id": 12, "name": "换装转场",
     "prompt": "Upper body close-up portrait, blonde athletic teenager's sports tank top "
               "being obscured by flying flour dust cloud, golden oven light flashing through, "
               "as the dust settles he is now wearing a formal white baker's uniform and clean white apron, "
               "sleeves neatly folded, hands lightly dusted with flour, "
               "transformation transition moment, commercial film costume-change effect, "
               "warm lighting, photorealistic, 9:16 vertical"},
    {"id": 13, "name": "专业面点师登场",
     "prompt": "Medium close-up shot, the same blonde teenager now transformed into formal white baker's "
               "uniform, clean white apron, standing at central marble workbench, "
               "expression quiet and focused, eyes gentle and delicate, "
               "both hands gently resting beside the dough, hands lightly dusted with flour, "
               "background four ovens emitting golden warm glow, wooden display cabinet and bread baskets blurred, "
               "character transformed from sloppy to refined and professional, strong contrast, "
               "medium close-up, photorealistic, 9:16 vertical"},
    {"id": 14, "name": "认真揉面手部特写",
     "prompt": "Stable top-down food commercial hand close-up, "
               "professional baker's hands earnestly kneading dough, fingers pressing, folding, "
               "pushing and pulling the dough, movements delicate and professional, "
               "dough soft smooth and elastic, hands lightly dusted with flour, "
               "central marble workbench clean with flour forming beautiful arc trails, "
               "warm yellow lighting, food advertisement quality, stable shot, high-detail, photorealistic, 9:16 vertical"},
    {"id": 15, "name": "面团回弹质感",
     "prompt": "Macro slow-motion tactile shot, smooth soft dough being gently pressed by palm "
               "then slowly bouncing back, dough surface delicate and elastic, "
               "white flour particles clinging to the surface, fingers gently lifting away from the dough, "
               "background premium wooden bakery warm light bokeh blur, "
               "food commercial macro, slow-motion tactile lens, high-detail, photorealistic, 9:16 vertical"},
    {"id": 16, "name": "侧脸专注特写",
     "prompt": "Side profile close-up portrait, blonde professional baker teenager, "
               "bright yellow slightly curly messy hair, white chef uniform, "
               "eyes gazing down at the dough, expression quiet and focused, "
               "face lightly dusted with flour, warm yellow side light illuminating the face, "
               "background wooden bakery and oven glow softly blurred, refined and delicate, "
               "lifestyle advertising portrait, photorealistic, 9:16 vertical"},
    {"id": 17, "name": "揉面越来越有力量",
     "prompt": "Low-angle close-up action shot, professional baker in white chef uniform kneading dough "
               "with increasing power, sleeves neatly folded, arms exerting force pressing the dough, "
               "flour gently flying up, upper body showing athletic strength, focused expression, "
               "rhythmic powerful movements like an athlete warming up, "
               "lifestyle advertising meets sports commercial fusion, "
               "background oven warm glow blurred, photorealistic, 9:16 vertical"},
    {"id": 18, "name": "双手沾满面粉",
     "prompt": "Extreme close-up of both palms, hands completely covered in white flour, "
               "fingers spread open, flour filling the palm lines, "
               "white chef uniform sleeves neatly folded, "
               "background premium wooden bakery warm bokeh light, fine dust particles in the air, "
               "like the second before a ritual begins, static freeze frame, high-detail, photorealistic, 9:16 vertical"},
    {"id": 19, "name": "撒粉动作",
     "prompt": "Low-angle upward shot, slow-motion, blonde professional baker teenager "
               "throwing white flour into the air with both hands like a basketball superstar's "
               "pre-game powder toss ritual, white flour exploding into a massive cloud under "
               "warm yellow lighting, bright yellow hair, white baker uniform, clean apron, "
               "background premium wooden bakery with log beam ceiling and oven golden rim light, "
               "athletic energy fused with baking aesthetics, slow-motion freeze frame, "
               "commercial visual climax, photorealistic, 9:16 vertical"},
    {"id": 20, "name": "面粉落下的表情",
     "prompt": "Slow-motion expression close-up portrait, white flour falling like snow slowly, "
               "blonde professional baker teenager facial close-up, bright yellow messy hair, "
               "white chef uniform lightly dusted with flour, eyes calm and confident, "
               "slight smile at corner of mouth, background oven golden glow softly blurred, "
               "floating dust particles in foreground, quiet but powerful, "
               "slow-motion portrait close-up, photorealistic, 9:16 vertical"},
    {"id": 21, "name": "面团揉成篮球大小",
     "prompt": "Direct top-down overhead shot of central marble workbench, "
               "professional baker's hands rapidly rounding the dough, "
               "the dough transforming from normal size into a giant round dough ball "
               "as big as a basketball, dough surface smooth and perfectly round, "
               "flour on the table forming circular trails, continuous fast-cut motion feel, "
               "clear shape transformation, photorealistic, 9:16 vertical"},
    {"id": 22, "name": "抱起巨大面团",
     "prompt": "Low-angle hero shot, blonde professional baker teenager holding a giant round "
               "dough ball as big as a basketball with both hands, "
               "the dough dominating the foreground, surface smooth and round with sense of weight, "
               "character wearing white baker uniform and apron, bright yellow hair, "
               "expression serious and confident, standing at central marble workbench, "
               "background oven warm glow and wooden bread display cabinet blurred, "
               "slight low angle, medium close-up, sports commercial quality, photorealistic, 9:16 vertical"},
    {"id": 23, "name": "第一人称抱球视角",
     "prompt": "First-person POV, both hands holding a giant round dough ball as big as a basketball, "
               "the dough occupying the foreground, hands dusted with flour, "
               "ahead is the open oven and central marble workbench, "
               "perspective like preparing to drive to the basket in basketball, "
               "slight wide-angle, athletic energy, commercial POV shot, photorealistic, 9:16 vertical"},
    {"id": 24, "name": "脚步启动",
     "prompt": "Low-angle foot close-up, professional baker wearing white chef pants and sneakers, "
               "doing agile small-forward footwork on the bakery kitchen floor, "
               "floor with traces of flour dust, apron hem slightly swaying, "
               "footwork carrying athletic energy, fast-cut commercial lens, "
               "slight motion blur, photorealistic, 9:16 vertical"},
    {"id": 25, "name": "胯下运球式换手",
     "prompt": "Half-body medium shot, 24mm slight wide-angle dynamic tracking shot, "
               "blonde professional baker teenager doing a between-the-legs dribble-style "
               "hand-switch with the giant round dough ball, body weight lowered, "
               "footwork agile, the dough transferring between hands like a basketball "
               "but keeping its soft weighty feel, white chef uniform and apron, "
               "bright yellow hair, background premium wooden bakery kitchen, "
               "movement playful and fun, strong contrast, small-forward body feel, "
               "slight motion blur, commercial fast-cut vibe, photorealistic, 9:16 vertical"},
    {"id": 26, "name": "烤箱篮筐视角",
     "prompt": "Oven interior first-person POV, the open oven mouth glowing golden like a basketball hoop, "
               "in the foreground the blonde professional baker teenager is throwing the giant "
               "round dough ball toward the camera, the dough flying toward the lens with clear arc, "
               "oven interior warm golden light, premium wooden bakery kitchen background blurred, "
               "basketball hoop perspective, sports commercial climax, photorealistic, 9:16 vertical"},
    {"id": 27, "name": "面团飞行",
     "prompt": "Side-angle tracking shot, giant round dough ball flying through the air toward "
               "the open oven, side tracking perspective, clear flight arc, "
               "background premium wooden bakery kitchen warm lighting and central marble workbench, "
               "blonde professional baker teenager just completing the throwing motion, "
               "white chef uniform, action like a game-winning shot, "
               "slight motion blur, tracking shot, commercial film climax, photorealistic, 9:16 vertical"},
    {"id": 28, "name": "命中烤箱",
     "prompt": "Open oven mouth close-up, hit moment, giant round dough ball precisely entering "
               "the oven, golden oven light illuminating the dough surface, "
               "the dough just landing on the baking tray, flour dust particles around, "
               "scoring moment like a basketball swishing through the net, strong freeze frame, "
               "sense of satisfaction, premium wooden bakery kitchen, photorealistic, 9:16 vertical"},
    {"id": 29, "name": "庆祝收尾",
     "prompt": "Medium shot low angle, hero freeze frame, after the dough successfully enters the oven, "
               "blonde professional baker teenager standing in the premium wooden bakery kitchen, "
               "patting his chest, doing a basketball superstar celebration pose with both hands "
               "pressing down and lifting one knee, expression confident and steady, "
               "white chef uniform lightly dusted with flour, bright yellow hair, "
               "background oven golden glow and wooden bread shelves blurred, "
               "strong contrast, commercial film ending freeze frame, photorealistic, 9:16 vertical"},
]


def call_generations(prompt: str, size: str = SIZE, timeout: int = 120) -> bytes:
    """Call gpt-image-2 images/generations, return PNG bytes"""
    url = f"{BASE_URL.rstrip('/')}/images/generations"
    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    body = {"model": MODEL, "prompt": prompt, "n": 1, "size": size}
    r = requests.post(url, headers=headers, json=body, timeout=timeout)
    if r.status_code >= 400:
        raise RuntimeError(f"API {r.status_code}: {r.text[:400]}")
    payload = r.json()
    item = payload["data"][0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    if item.get("url"):
        return requests.get(item["url"], timeout=120).content
    raise RuntimeError(f"No image data in response: {str(payload)[:300]}")


def save_image(png_bytes: bytes, path: Path):
    """保存 PNG 并验证"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_bytes)
    img = Image.open(io.BytesIO(png_bytes))
    print(f"  ✓ 保存 {path.name}  ({img.size[0]}x{img.size[1]})")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"输出目录: {OUT_DIR}")
    print(f"共 {len(SHOTS)} 个镜头, 模型={MODEL}, 尺寸={SIZE}\n")

    # 先检查参考图是否存在
    ref_style_hint = ""
    for ref_path in REF_IMAGES:
        if Path(ref_path).exists():
            ref_style_hint += f"reference visual style from provided assets, "
            break

    success = 0
    fail = 0

    MAX_RETRIES = 3

    for i, shot in enumerate(SHOTS):
        shot_id = shot["id"]
        shot_name = shot["name"]
        prompt = ref_style_hint + shot["prompt"]
        out_path = OUT_DIR / f"{shot_id:02d}_{shot_name}.png"

        if out_path.exists():
            print(f"[{shot_id:02d}/29] {shot_name} — already exists, skip")
            success += 1
            continue

        ok = False
        for attempt in range(1, MAX_RETRIES + 1):
            tag = f"(attempt {attempt}/{MAX_RETRIES})" if attempt > 1 else ""
            print(f"[{shot_id:02d}/29] {shot_name} {tag}".strip(), end=" ... ", flush=True)
            try:
                png_bytes = call_generations(prompt, timeout=180)
                save_image(png_bytes, out_path)
                success += 1
                ok = True
                break
            except Exception as e:
                print(f"fail: {e}")
                if attempt < MAX_RETRIES:
                    wait = 5 * attempt
                    print(f"  retry in {wait}s...")
                    time.sleep(wait)
                else:
                    print(f"  GIVING UP after {MAX_RETRIES} tries")
                    traceback.print_exc()
                    fail += 1

        # 避免触发频率限制
        if i < len(SHOTS) - 1:
            time.sleep(2)

    print(f"\n{'='*50}")
    print(f"DONE! success={success}, fail={fail}")
    print(f"Output: {OUT_DIR}")


if __name__ == "__main__":
    main()
