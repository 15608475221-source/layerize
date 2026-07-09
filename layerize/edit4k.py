"""图改图 → 原生 4K(Nano Banana Pro / gemini-3-pro-image)。

读入一张图 + 提示词,调用网关的 generateContent 接口按 prompt 重绘,
请求 imageSize=4K(可选 1K/2K),直接保存模型返回的原始分辨率,不做任何缩放。

用法(在仓库根目录,或先设 PYTHONPATH):
  $env:PYTHONPATH="C:\\Users\\dengqile\\layerize"
  python -m layerize.edit4k "D:\\Desktop\\in.png" "把背景换成夜晚城市霓虹" `
      [--image-size 4K] [--aspect 16:9] [-o D:\\Desktop\\out.png]

Key/网关从 .env 读取(OPENAI_API_KEY / OPENAI_BASE_URL),与 layerize 其余部分一致。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
from PIL import Image

from .config import load_config
from . import gemini as gem

# Nano Banana Pro 支持的宽高比档位
_RATIOS = {
    "1:1": 1.0, "2:3": 2 / 3, "3:2": 3 / 2, "3:4": 3 / 4, "4:3": 4 / 3,
    "4:5": 4 / 5, "5:4": 5 / 4, "9:16": 9 / 16, "16:9": 16 / 9, "21:9": 21 / 9,
}


def _nearest_ratio(w: int, h: int) -> str:
    ar = w / h
    return min(_RATIOS, key=lambda k: abs(_RATIOS[k] - ar))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="图改图 → 原生 4K(Nano Banana Pro)")
    p.add_argument("image", help="原图路径")
    p.add_argument("prompt", help="改图指令(想把图改成什么)")
    p.add_argument("--image-size", default="4K", choices=["1K", "2K", "4K"],
                   help="输出分辨率档位(默认 4K)")
    p.add_argument("--aspect", default=None,
                   help="输出宽高比,如 16:9;默认按原图自动选最接近的档位")
    p.add_argument("--model", default="gemini-3-pro-image", help="模型名")
    p.add_argument("-o", "--out", default=None,
                   help="输出路径(默认:桌面,原名加 _4k 后缀)")
    p.add_argument("--gemini-base", default=None,
                   help="Gemini base(默认从 OPENAI_BASE_URL 同主机推导 /v1beta)")
    args = p.parse_args(argv)

    cfg = load_config()
    if not cfg.is_ready:
        raise SystemExit("未配置 API Key:请在 .env 设置 OPENAI_API_KEY。")

    src = Image.open(args.image).convert("RGB")
    W, H = src.size
    rgb = np.asarray(src)

    ratio = args.aspect or _nearest_ratio(W, H)
    gbase = args.gemini_base or gem.gemini_base_from_openai(cfg.base_url)

    print(f"原图 {W}x{H} → 请求 {args.image_size} / {ratio}  模型={args.model}")
    out = gem.generate_image(
        rgb, args.prompt,
        base_url=gbase, api_key=cfg.api_key, model=args.model,
        aspect_ratio=ratio, image_size=args.image_size,
    )
    if out.ndim == 3 and out.shape[2] == 4:
        out = out[:, :, :3]

    if args.out:
        out_path = args.out
    else:
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        stem = os.path.splitext(os.path.basename(args.image))[0]
        out_path = os.path.join(desktop, f"{stem}_4k.png")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    Image.fromarray(out).save(out_path)
    oh, ow = out.shape[:2]
    print(f"已保存:{out_path}  实际输出 {ow}x{oh}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
