"""分割:rembg 主体抠图;numpy 频谱残差显著性提取装饰元素;背景蒙版。

所有蒙版为 uint8 (H,W),0/255。
"""

from __future__ import annotations

import numpy as np


def _require_cv2():
    try:
        import cv2
    except ImportError as e:  # pragma: no cover
        raise SystemExit("缺少依赖 opencv-python。请运行:\n  pip install opencv-python") from e
    return cv2


_REMBG_SESSION = None


def subject_alpha(rgb: np.ndarray, model: str = "u2net") -> np.ndarray:
    """用 rembg 抠主体,返回 alpha 通道 (H,W) uint8(0~255,255=主体)。"""
    global _REMBG_SESSION
    try:
        from rembg import remove, new_session
    except ImportError as e:  # pragma: no cover
        raise SystemExit(
            "缺少依赖 rembg。请运行:\n  pip install rembg onnxruntime"
        ) from e
    if _REMBG_SESSION is None:
        _REMBG_SESSION = new_session(model)
    out = remove(rgb, session=_REMBG_SESSION)  # RGBA ndarray
    if out.shape[2] == 4:
        return out[:, :, 3].astype(np.uint8)
    # 个别后端可能返回 RGB,退化为全不透明
    h, w = rgb.shape[:2]
    return np.full((h, w), 255, dtype=np.uint8)


def subject_mask(rgb: np.ndarray, model: str = "u2net", thresh: int = 128) -> np.ndarray:
    """主体二值蒙版(基于 alpha 阈值化 + 填洞)。"""
    cv2 = _require_cv2()
    alpha = subject_alpha(rgb, model=model)
    _, m = cv2.threshold(alpha, thresh, 255, cv2.THRESH_BINARY)
    # 形态学闭运算填补小洞
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, kernel)
    return m


def spectral_residual_saliency(rgb: np.ndarray, work_size: int = 128) -> np.ndarray:
    """纯 numpy 实现的频谱残差显著性图,返回 (H,W) float 0~1。

    避免依赖 opencv-contrib 的 cv2.saliency 模块。
    """
    cv2 = _require_cv2()
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    small = cv2.resize(gray, (work_size, work_size))

    f = np.fft.fft2(small)
    log_amp = np.log(np.abs(f) + 1e-8)
    phase = np.angle(f)
    avg = cv2.blur(log_amp, (3, 3))
    spectral_residual = log_amp - avg
    combined = np.exp(spectral_residual + 1j * phase)
    sal = np.abs(np.fft.ifft2(combined)) ** 2
    sal = cv2.GaussianBlur(sal, (0, 0), sigmaX=work_size / 32.0)

    sal = cv2.resize(sal, (w, h))
    lo, hi = float(sal.min()), float(sal.max())
    if hi - lo < 1e-8:
        return np.zeros((h, w), dtype=np.float32)
    return ((sal - lo) / (hi - lo)).astype(np.float32)


def decoration_mask(
    rgb: np.ndarray,
    exclude: np.ndarray,
    sal_thresh: float = 0.35,
    min_area_frac: float = 0.0008,
    max_area_frac: float = 0.5,
) -> np.ndarray:
    """启发式装饰元素蒙版 = 显著区域 − exclude(主体∪文字),并按连通块面积过滤。

    exclude: uint8 (H,W) 0/255,需要从显著区域中剔除的区域。
    """
    cv2 = _require_cv2()
    h, w = rgb.shape[:2]
    sal = spectral_residual_saliency(rgb)
    raw = (sal >= sal_thresh).astype(np.uint8) * 255
    raw[exclude > 0] = 0

    # 形态学整理
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    raw = cv2.morphologyEx(raw, cv2.MORPH_OPEN, kernel)
    raw = cv2.morphologyEx(raw, cv2.MORPH_CLOSE, kernel)

    total = h * w
    out = np.zeros((h, w), dtype=np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(raw, connectivity=8)
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA]
        frac = area / total
        if min_area_frac <= frac <= max_area_frac:
            out[labels == i] = 255
    return out


def invert_union(masks: list[np.ndarray], shape: tuple[int, int]) -> np.ndarray:
    """背景蒙版 = 全图 − 所有前景蒙版的并集。"""
    h, w = shape
    union = np.zeros((h, w), dtype=np.uint8)
    for m in masks:
        union = np.maximum(union, m)
    bg = np.full((h, w), 255, dtype=np.uint8)
    bg[union > 0] = 0
    return bg
