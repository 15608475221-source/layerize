"""前景层边缘优化(本地、忠实,不改元素形态)。

- 去碎点:移除孤立小连通块
- alpha 抗锯齿:轻羽化让边缘自然过渡
- 去色溢出:把边缘一圈像素的颜色用内部像素回填,消除绿边/白边/黑边
所有处理只动 alpha 与极薄的边缘颜色,不生成、不改造型。
"""

from __future__ import annotations

import numpy as np


def _cv2():
    import cv2

    return cv2


def remove_specks(alpha: np.ndarray, min_area_frac: float = 0.0003) -> np.ndarray:
    """移除面积小于阈值的孤立连通块(去抠图杂点)。"""
    cv2 = _cv2()
    h, w = alpha.shape[:2]
    binm = (alpha > 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(binm, connectivity=8)
    out = alpha.copy()
    min_area = max(1, int(min_area_frac * h * w))
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < min_area:
            out[labels == i] = 0
    return out


def decontaminate_edges(rgb: np.ndarray, alpha: np.ndarray, ring: int = 2) -> np.ndarray:
    """去色溢出:用 alpha 内部像素向边缘外扩,覆盖被抠边污染的一圈颜色。

    返回处理后的 rgb(只在边缘薄环改动)。
    """
    cv2 = _cv2()
    solid = (alpha >= 200).astype(np.uint8)
    if solid.sum() == 0:
        return rgb
    # 用最近的实心像素颜色填充薄环区域
    inpaint_zone = cv2.dilate(solid, np.ones((2 * ring + 1, 2 * ring + 1), np.uint8)) - solid
    if inpaint_zone.sum() == 0:
        return rgb
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    filled = cv2.inpaint(bgr, inpaint_zone.astype(np.uint8) * 255, 3, cv2.INPAINT_TELEA)
    out = rgb.copy()
    sel = inpaint_zone > 0
    out[sel] = cv2.cvtColor(filled, cv2.COLOR_BGR2RGB)[sel]
    return out


def feather_alpha(alpha: np.ndarray, sigma: float = 0.8) -> np.ndarray:
    """对 alpha 轻微羽化做抗锯齿(不明显改变覆盖范围)。"""
    cv2 = _cv2()
    if sigma <= 0:
        return alpha
    return cv2.GaussianBlur(alpha, (0, 0), sigma)


def optimize_layer(
    rgb: np.ndarray,
    alpha: np.ndarray,
    *,
    min_area_frac: float = 0.0003,
    decontam: bool = True,
    feather: float = 0.8,
) -> tuple[np.ndarray, np.ndarray]:
    """对单个前景层做边缘优化,返回 (rgb, alpha)。"""
    a = remove_specks(alpha, min_area_frac=min_area_frac)
    out_rgb = decontaminate_edges(rgb, a, ring=2) if decontam else rgb
    a = feather_alpha(a, sigma=feather)
    return out_rgb, a
