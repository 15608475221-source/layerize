"""命令行入口与流水线编排:图片 → 分层 → 背景重建 → 写 PSD。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from . import segment
from .config import load_config
from .desktop import desktop_dir
from .inpaint import reconstruct_background
from .psd import Layer, write_psd


def _load_rgb(path: Path) -> np.ndarray:
    from PIL import Image

    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        # 将透明区域铺白后转 RGB,保证背景层不透明
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img).convert("RGB")
    else:
        img = img.convert("RGB")
    return np.asarray(img)


def _extract(rgb: np.ndarray, mask: np.ndarray, feather: float = 0.0) -> np.ndarray:
    """按蒙版从原图取出 RGBA 图层。feather>0 时对 alpha 做轻微羽化。"""
    h, w = rgb.shape[:2]
    alpha = mask
    if feather > 0:
        import cv2

        alpha = cv2.GaussianBlur(mask, (0, 0), feather)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[:, :, :3] = rgb
    out[:, :, 3] = alpha
    return out


def _nonempty(mask: np.ndarray) -> bool:
    return bool((mask > 0).any())


def run(args: argparse.Namespace) -> int:
    in_path = Path(args.image).expanduser().resolve()
    if not in_path.is_file():
        print(f"错误:找不到图片 {in_path}", file=sys.stderr)
        return 2

    config = load_config(api_key=args.api_key, base_url=args.base_url, model=args.model)
    if args.inpaint_engine == "gpt" and not config.is_ready:
        print("  ! 未检测到 API Key(OPENAI_API_KEY),gpt 引擎将回退到 cv2。")

    print(f"[1/6] 载入图片:{in_path.name}")
    rgb = _load_rgb(in_path)
    h, w = rgb.shape[:2]
    print(f"      尺寸 {w}x{h}")

    # 文字层
    text_m = np.zeros((h, w), dtype=np.uint8)
    if not args.no_text:
        print("[2/6] OCR 文字检测与精抠 ...")
        from . import ocr

        text_m, boxes = ocr.text_mask(rgb, lang=args.lang, refine=not args.text_box)
        print(f"      检测到 {len(boxes)} 处文字区域")
    else:
        print("[2/6] 跳过文字层(--no-text)")

    # 主体层
    subject_rgb = rgb  # 默认用原图像素(忠实抠图)
    if args.subject_engine == "gemini":
        print("[3/6] 主体抠图(Gemini gemini-3-pro-image,绿幕色键)...")
        from . import gemini as gem

        gbase = args.gemini_base or gem.gemini_base_from_openai(config.base_url)
        if not config.is_ready:
            print("  ! 未配置 API Key,Gemini 不可用,回退 rembg。")
            subj_m = segment.subject_mask(rgb, model=args.rembg_model)
        else:
            try:
                subject_rgb, subj_alpha = gem.cutout_subject(
                    rgb, base_url=gbase, api_key=config.api_key,
                    model=args.gemini_model, subject_desc=args.subject_desc,
                    target_size=(w, h),
                )
                subj_m = (subj_alpha > 128).astype(np.uint8) * 255
                print("      ⚠ Gemini 为重绘式抠图,主体非原图逐像素")
            except Exception as e:  # noqa: BLE001
                print(f"  ! Gemini 抠图失败({e}),回退 rembg。")
                subject_rgb = rgb
                subj_m = segment.subject_mask(rgb, model=args.rembg_model)
    else:
        print("[3/6] 主体抠图(rembg)...")
        subj_m = segment.subject_mask(rgb, model=args.rembg_model)
    subj_m[text_m > 0] = 0  # 文字优先级更高

    # 装饰层
    if args.no_decoration:
        print("[4/6] 跳过装饰层(--no-decoration)")
        deco_m = np.zeros((h, w), dtype=np.uint8)
    else:
        print("[4/6] 装饰元素提取(显著性启发式)...")
        exclude = np.maximum(text_m, subj_m)
        deco_m = segment.decoration_mask(rgb, exclude=exclude)

    # 背景重建
    print(f"[5/6] 背景重建(引擎:{args.inpaint_engine})...")
    hole = np.maximum(np.maximum(text_m, subj_m), deco_m)
    bg_rgb, used_engine = reconstruct_background(rgb, hole, args.inpaint_engine, config)
    print(f"      实际引擎:{used_engine}")

    # 组装图层(自上而下)
    print("[6/6] 组装 PSD ...")
    layers: list[Layer] = []
    layers.append(Layer("原图参考 Original", _extract(rgb, np.full((h, w), 255, np.uint8)), visible=False))
    if _nonempty(text_m):
        layers.append(Layer("文字 Text", _extract(rgb, text_m)))
    if _nonempty(subj_m):
        layers.append(Layer("主体 Subject", _extract(subject_rgb, subj_m, feather=args.feather)))
    if _nonempty(deco_m):
        layers.append(Layer("装饰 Decorations", _extract(rgb, deco_m, feather=args.feather)))
    layers.append(Layer("背景 Background", _extract(bg_rgb, np.full((h, w), 255, np.uint8))))

    out_path = _resolve_out(args.out, in_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    write_psd(layers, (h, w), str(out_path))

    print(f"\n[完成] {out_path}")
    print(f"   图层:{', '.join(l.name for l in layers)}")
    return 0


def _resolve_out(out_arg: str | None, in_path: Path) -> Path:
    stem = in_path.stem + "_layered.psd"
    if not out_arg:
        return desktop_dir() / stem
    p = Path(out_arg).expanduser()
    if p.is_dir() or out_arg.endswith(("/", "\\")):
        return p / stem
    if p.suffix.lower() != ".psd":
        return p.with_suffix(".psd")
    return p


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="layerize",
        description="图片自动分层(文字/主体/装饰/背景)→ 分层 PSD 导出。",
    )
    p.add_argument("image", help="输入 PNG/JPG 路径")
    p.add_argument("--out", help="输出 PSD 路径或目录(默认:桌面/<名>_layered.psd)")
    p.add_argument(
        "--inpaint-engine",
        choices=["gpt", "cv2", "none"],
        default="gpt",
        help="背景重建引擎(默认 gpt,失败回退 cv2)",
    )
    p.add_argument("--model", default=None, help="图像模型名(默认 gpt-image-2)")
    p.add_argument("--base-url", default=None, help="OpenAI 兼容网关 base_url")
    p.add_argument("--api-key", default=None, help="API Key(默认读环境变量 OPENAI_API_KEY)")
    p.add_argument("--lang", default="ch", help="OCR 语言(rapidocr,默认 ch)")
    p.add_argument(
        "--subject-engine",
        choices=["rembg", "gemini"],
        default="rembg",
        help="主体抠图引擎(默认 rembg 本地忠实;gemini 用 gemini-3-pro-image 绿幕色键,重绘式)",
    )
    p.add_argument("--gemini-model", default="gemini-3-pro-image", help="Gemini 图像模型名")
    p.add_argument(
        "--subject-desc",
        default="the main foreground subject",
        help="(gemini 抠图)精确描述要保留的主体,如 'the central basketball player character'",
    )
    p.add_argument("--gemini-base", default=None, help="Gemini base(默认从 base_url 同主机推导 /v1beta)")
    p.add_argument("--rembg-model", default="u2net", help="rembg 模型(默认 u2net)")
    p.add_argument("--feather", type=float, default=1.0, help="主体/装饰边缘羽化强度(默认 1.0,0 关闭)")
    p.add_argument("--no-text", action="store_true", help="跳过文字层")
    p.add_argument("--no-decoration", action="store_true", help="跳过装饰层")
    p.add_argument("--text-box", action="store_true", help="文字用整框而非笔画精抠")
    return p


def main(argv: list[str] | None = None) -> int:
    # Windows 控制台默认 GBK,确保中文/符号输出不因编码报错
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
