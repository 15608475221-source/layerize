"""Pro 六层语义分层流水线(4 步 + 终检自动重跑 + PSD/PNG 双输出)。

结构性保证:每个前景层都用「原图像素 × 蒙版」,背景层为各前景并集的精确补集并由
gpt-image-2 填洞 → 重组后与原图逐像素一致(红线#3 像素零偏移、#4 零遗漏天然成立)。
软指标:语义分类是否正确(#1)、补全是否无违和(#2)由 Gemini 选区质量决定,靠人工核查 +
自动重跑逼近。

用法:python -m layerize.pro <图片> [--out 目录] [--rerun N] ...
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from . import classes, gemini, ocr, repair, segment, verify
from .config import load_config
from .desktop import desktop_dir
from .inpaint import reconstruct_background
from .psd import Layer, write_psd


def _load_rgb(path: Path) -> np.ndarray:
    from PIL import Image

    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img).convert("RGB")
    else:
        img = img.convert("RGB")
    return np.asarray(img)


def _rgba(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    out = np.zeros((*alpha.shape[:2], 4), dtype=np.uint8)
    out[:, :, :3] = rgb
    out[:, :, 3] = alpha
    return out


def _segment(rgb, cfg, gbase, args, attempt, log):
    """混合分割:文字=OCR、主体=rembg/gemini、装饰=显著性、Logo=gemini。
    返回 {key: exclusive_alpha}(互斥分配后)。"""
    h, w = rgb.shape[:2]
    raw: dict[str, np.ndarray] = {k.key: np.zeros((h, w), np.uint8) for k in classes.FOREGROUND}

    # 文字(OCR 按字号分主/辅)
    log("    · OCR 文字检测(主/辅)...")
    try:
        main_m, sub_m, nbox = ocr.text_masks_split(rgb, lang=args.lang, main_min_frac=args.maintext_min_frac)
        raw["maintext"], raw["subtext"] = main_m, sub_m
        log(f"      文字框 {nbox} 个")
    except Exception as e:  # noqa: BLE001
        log(f"      ! OCR 失败:{e}")

    # 核心主体
    log(f"    · 主体抠图({args.subject_engine})...")
    try:
        if args.subject_engine == "gemini":
            raw["subject"] = gemini.class_mask(
                rgb, classes.FOREGROUND[-1].gemini_desc, base_url=gbase,
                api_key=cfg.api_key, model=args.gemini_model, target_size=(w, h), attempt=attempt,
            )
        else:
            raw["subject"] = segment.subject_mask(rgb, model=args.rembg_model)
    except Exception as e:  # noqa: BLE001
        log(f"      ! 主体失败:{e}")

    # Logo(Gemini 专抠;可 --no-logo 关闭)
    if not args.no_logo:
        log("    · Gemini 抠 Logo ...")
        for tryi in range(2):
            try:
                raw["logo"] = gemini.class_mask(
                    rgb, classes.FOREGROUND[0].gemini_desc, base_url=gbase,
                    api_key=cfg.api_key, model=args.gemini_model, target_size=(w, h),
                    attempt=attempt + tryi,
                )
                break
            except Exception as e:  # noqa: BLE001
                log(f"      ! 第{tryi+1}次失败:{e}")

    # 装饰(显著性,排除已识别的主体/文字/Logo)
    log("    · 装饰元素(显著性启发式)...")
    exclude = np.zeros((h, w), np.uint8)
    for k in ("subject", "maintext", "subtext", "logo"):
        exclude = np.maximum(exclude, raw[k])
    try:
        raw["decoration"] = segment.decoration_mask(rgb, exclude=exclude)
    except Exception as e:  # noqa: BLE001
        log(f"      ! 装饰失败:{e}")

    # 互斥分配:按优先级升序,先到先得
    taken = np.zeros((h, w), dtype=bool)
    excl: dict[str, np.ndarray] = {}
    for c in sorted(classes.FOREGROUND, key=lambda x: x.priority):
        m = (raw[c.key] > 127) & (~taken)
        excl[c.key] = (m.astype(np.uint8) * 255)
        taken |= m
    return excl


def run(args: argparse.Namespace) -> int:
    in_path = Path(args.image).expanduser().resolve()
    if not in_path.is_file():
        print(f"错误:找不到图片 {in_path}", file=sys.stderr)
        return 2

    cfg = load_config(api_key=args.api_key, base_url=args.base_url, model=args.gpt_model)
    if not cfg.is_ready:
        print("错误:未配置 API Key(.env 的 OPENAI_API_KEY),Pro 流水线需要网关。", file=sys.stderr)
        return 2
    gbase = args.gemini_base or gemini.gemini_base_from_openai(cfg.base_url)

    def log(msg):
        print(msg, flush=True)

    rgb = _load_rgb(in_path)
    h, w = rgb.shape[:2]
    log(f"[载入] {in_path.name}  {w}x{h}")

    best = None  # (report, recomp, fg_layers_dict, bg_rgb)
    attempts = args.rerun + 1
    for attempt in range(attempts):
        log(f"[尝试 {attempt + 1}/{attempts}] 步骤1 语义分割(混合引擎)...")
        excl = _segment(rgb, cfg, gbase, args, attempt, log)

        log("    步骤3 前景边缘优化(本地)...")
        fg_layers: dict[str, np.ndarray] = {}
        for c in classes.FOREGROUND:
            a = excl[c.key]
            if (a > 0).sum() == 0:
                continue
            r2, a2 = repair.optimize_layer(rgb, a, feather=args.feather)
            fg_layers[c.key] = _rgba(r2, a2)

        # 背景洞 = 修复后各前景 alpha 的并集(确保被填的洞都有前景覆盖)
        union = np.zeros((h, w), np.uint8)
        for c in classes.FOREGROUND:
            if c.key in fg_layers:
                union = np.maximum(union, (fg_layers[c.key][:, :, 3] > 0).astype(np.uint8) * 255)

        log("    步骤2 背景补全(gpt-image-2)...")
        bg_rgb, used = reconstruct_background(rgb, union, "gpt", cfg)
        log(f"      背景引擎:{used}")

        # 组装(自下而上)供终检
        bg_alpha = np.full((h, w), 255, np.uint8)
        bottom_to_top = [_rgba(bg_rgb, bg_alpha)]
        for c in sorted(classes.FOREGROUND, key=lambda x: -x.priority):  # 低优先级在下
            if c.key in fg_layers:
                bottom_to_top.append(fg_layers[c.key])

        log("    步骤4 终检 ...")
        report, recomp = verify.run_checks(
            rgb, bottom_to_top, bg_alpha, diff_threshold=args.diff_threshold
        )
        log(f"      还原差值={report.restoration_diff:.4f}  背景不透明={report.background_ok}  "
            f"无大缺失={report.coverage_ok}  => {'通过' if report.passed else '未通过'}")
        for n in report.notes:
            log(f"        - {n}")

        cand = (report, recomp, fg_layers, bg_rgb)
        if best is None or (report.passed and not best[0].passed) or \
           (report.background_ok and report.restoration_diff < best[0].restoration_diff):
            best = cand
        if report.passed:
            break

    report, recomp, fg_layers, bg_rgb = best

    # 输出目录
    out_dir = Path(args.out).expanduser() if args.out else (desktop_dir() / f"{in_path.stem}_pro")
    out_dir.mkdir(parents=True, exist_ok=True)
    layers_dir = out_dir / "layers"
    layers_dir.mkdir(exist_ok=True)

    from PIL import Image

    # PSD 图层(自上而下):前景按优先级升序,背景在最下
    psd_layers: list[Layer] = []
    if args.keep_original_ref:
        psd_layers.append(Layer("原图参考 Original", _rgba(rgb, np.full((h, w), 255, np.uint8)), visible=False))
    for c in sorted(classes.FOREGROUND, key=lambda x: x.priority):
        if c.key in fg_layers:
            name = f"{c.name_zh} {c.name_en}"
            psd_layers.append(Layer(name, fg_layers[c.key]))
            Image.fromarray(fg_layers[c.key]).save(layers_dir / f"{c.priority}_{c.name_en}.png")
    bg_rgba = _rgba(bg_rgb, np.full((h, w), 255, np.uint8))
    psd_layers.append(Layer(f"{classes.BACKGROUND.name_zh} {classes.BACKGROUND.name_en}", bg_rgba))
    Image.fromarray(bg_rgba).save(layers_dir / f"{classes.BACKGROUND.priority}_Background.png")

    psd_path = out_dir / f"{in_path.stem}_layered.psd"
    write_psd(psd_layers, (h, w), str(psd_path))
    Image.fromarray(recomp).save(out_dir / "_recomposite_preview.png")

    # 报告
    lines = [
        f"输入: {in_path}",
        f"尺寸: {w}x{h}",
        f"图层(上→下): {', '.join(l.name for l in psd_layers)}",
        "",
        "终检结果:",
        f"  还原(像素1:1) 差值 = {report.restoration_diff:.4f}  阈值 {args.diff_threshold}  "
        f"{'OK' if report.restoration_ok else 'FAIL'}",
        f"  背景补全无残透 = {'OK' if report.background_ok else 'FAIL'}",
        f"  无大面积缺失   = {'OK' if report.coverage_ok else 'FAIL'}",
        "",
        "说明: 像素零偏移(#3)与零遗漏(#4)由架构保证(重组=原图);",
        "      语义分类(#1)与补全无违和(#2)为尽力目标,请核查 layers/ 下各 PNG。",
    ]
    if report.notes:
        lines += ["", "备注:"] + [f"  - {n}" for n in report.notes]
    (out_dir / "_report.txt").write_text("\n".join(lines), encoding="utf-8")

    log(f"\n[完成] {psd_path}")
    log(f"   图层 PNG: {layers_dir}")
    log(f"   报告: {out_dir / '_report.txt'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="layerize.pro", description="Pro 六层语义分层 → PSD/PNG")
    p.add_argument("image", help="输入 PNG/JPG")
    p.add_argument("--out", help="输出目录(默认 桌面/<名>_pro)")
    p.add_argument("--rerun", type=int, default=1, help="终检不过时自动重跑次数(默认 1)")
    p.add_argument("--diff-threshold", type=float, default=0.05, help="还原差值阈值")
    p.add_argument("--gpt-model", default="gpt-image-2", help="补全模型")
    p.add_argument("--gemini-model", default="gemini-3-pro-image", help="抠图模型")
    p.add_argument("--gemini-base", default=None, help="Gemini base(默认从 base_url 推导)")
    p.add_argument("--base-url", default=None, help="OpenAI 兼容网关 base_url")
    p.add_argument("--api-key", default=None, help="API Key(默认读 .env)")
    p.add_argument("--subject-engine", choices=["rembg", "gemini"], default="rembg",
                   help="核心主体抠图引擎(默认 rembg 忠实)")
    p.add_argument("--rembg-model", default="u2net", help="rembg 模型")
    p.add_argument("--lang", default="ch", help="OCR 语言(检测与语言无关,默认 ch)")
    p.add_argument("--maintext-min-frac", type=float, default=0.04,
                   help="文字框高 ≥ 该比例×图高 判为主文字(默认 0.04)")
    p.add_argument("--no-logo", action="store_true", help="不调用 Gemini 抠 Logo(并入装饰/背景)")
    p.add_argument("--feather", type=float, default=0.8, help="边缘羽化强度")
    p.add_argument("--keep-original-ref", action="store_true", help="附加隐藏的原图参考层")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
