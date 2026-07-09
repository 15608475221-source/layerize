"""终检:重组所有图层对照原图,做还原/独立/补全/完整校验。"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


def composite(layers_bottom_to_top: list[np.ndarray]) -> np.ndarray:
    """alpha-over 合成(自下而上),返回 RGB uint8。第一层应为不透明背景。"""
    if not layers_bottom_to_top:
        raise ValueError("无图层")
    base = layers_bottom_to_top[0]
    out = base[:, :, :3].astype(np.float32)
    for layer in layers_bottom_to_top[1:]:
        a = (layer[:, :, 3:4].astype(np.float32)) / 255.0
        out = layer[:, :, :3].astype(np.float32) * a + out * (1.0 - a)
    return np.clip(out, 0, 255).astype(np.uint8)


@dataclass
class CheckReport:
    restoration_diff: float          # 重组 vs 原图,均值绝对差(0~1)
    restoration_ok: bool
    background_opaque: bool          # 背景层是否无残留透明
    background_ok: bool
    worst_bbox: tuple[int, int, int, int] | None  # 差异最大区域 (x0,y0,x1,y1)
    coverage_ok: bool                # 无大面积缺失
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.restoration_ok and self.background_ok and self.coverage_ok


def _worst_region(diff_gray: np.ndarray, block: int = 64) -> tuple[tuple[int, int, int, int], float]:
    """把差异图按块求和,返回差异最大块的 bbox 与其归一化均值。"""
    h, w = diff_gray.shape
    best = (0, 0, min(block, w), min(block, h))
    best_val = -1.0
    for y in range(0, h, block):
        for x in range(0, w, block):
            patch = diff_gray[y:y + block, x:x + block]
            v = float(patch.mean())
            if v > best_val:
                best_val = v
                best = (x, y, min(x + block, w), min(y + block, h))
    return best, best_val / 255.0


def run_checks(
    original_rgb: np.ndarray,
    layers_bottom_to_top: list[np.ndarray],
    background_alpha: np.ndarray,
    *,
    diff_threshold: float = 0.05,
    coverage_block_threshold: float = 0.25,
) -> tuple[CheckReport, np.ndarray]:
    """返回 (报告, 重组图)。"""
    recomp = composite(layers_bottom_to_top)
    diff = np.abs(recomp.astype(np.int16) - original_rgb.astype(np.int16)).astype(np.float32)
    diff_gray = diff.mean(axis=2)
    restoration_diff = float(diff_gray.mean() / 255.0)
    bbox, worst_val = _worst_region(diff_gray)

    notes: list[str] = []
    restoration_ok = restoration_diff <= diff_threshold
    if not restoration_ok:
        notes.append(f"还原差值 {restoration_diff:.3f} > 阈值 {diff_threshold:.3f}")

    bg_transparent_frac = float((background_alpha < 250).mean())
    background_opaque = bg_transparent_frac < 0.001
    if not background_opaque:
        notes.append(f"背景层仍有 {bg_transparent_frac*100:.2f}% 透明像素")

    coverage_ok = worst_val <= coverage_block_threshold
    if not coverage_ok:
        notes.append(f"存在大面积差异块(归一化 {worst_val:.3f})于 {bbox}")

    report = CheckReport(
        restoration_diff=restoration_diff,
        restoration_ok=restoration_ok,
        background_opaque=background_opaque,
        background_ok=background_opaque,
        worst_bbox=bbox if not coverage_ok else None,
        coverage_ok=coverage_ok,
        notes=notes,
    )
    return report, recomp
