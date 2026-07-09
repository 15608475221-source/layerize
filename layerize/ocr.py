"""文字层:rapidocr 检测文字区域,再做笔画级精抠,得到文字蒙版。

输出的蒙版为 uint8(0/255),255 表示文字像素。
"""

from __future__ import annotations

import numpy as np


def _require_rapidocr():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as e:  # pragma: no cover
        raise SystemExit(
            "缺少依赖 rapidocr-onnxruntime。请运行:\n"
            "  pip install rapidocr-onnxruntime"
        ) from e
    return RapidOCR


def _require_cv2():
    try:
        import cv2
    except ImportError as e:  # pragma: no cover
        raise SystemExit("缺少依赖 opencv-python。请运行:\n  pip install opencv-python") from e
    return cv2


def detect_text_boxes(rgb: np.ndarray, lang: str = "ch") -> list[np.ndarray]:
    """返回检测到的文字多边形列表,每个为 (4,2) int32 顶点数组。"""
    RapidOCR = _require_rapidocr()
    engine = RapidOCR()
    # RapidOCR 接受 BGR ndarray 或路径;这里传 RGB 也可识别,但为稳妥转 BGR
    cv2 = _require_cv2()
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    result, _ = engine(bgr)
    boxes: list[np.ndarray] = []
    if not result:
        return boxes
    for item in result:
        box = np.array(item[0], dtype=np.float32).reshape(-1, 2)
        boxes.append(box.astype(np.int32))
    return boxes


def _refine_box(gray_crop: np.ndarray, cv2) -> np.ndarray:
    """在单个文字框内做笔画级二值化,返回 0/255 蒙版(文字=255)。

    同时尝试「暗字亮底」与「亮字暗底」两种极性,选前景占比更合理的一种;
    都不合理则返回全 255(退化为整块区域)。
    """
    if gray_crop.size == 0:
        return gray_crop
    # Otsu 双极性
    _, dark = cv2.threshold(gray_crop, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    _, light = cv2.threshold(gray_crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    def ratio(m):
        return float((m > 0).mean())

    best = None
    for m in (dark, light):
        r = ratio(m)
        if 0.02 <= r <= 0.6:  # 文字笔画在框内通常占 2%~60%
            if best is None or abs(r - 0.2) < abs(ratio(best) - 0.2):
                best = m
    if best is None:
        return np.full_like(gray_crop, 255)
    # 轻微膨胀让笔画更完整
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2, 2))
    return cv2.dilate(best, kernel, iterations=1)


def text_mask(
    rgb: np.ndarray,
    lang: str = "ch",
    refine: bool = True,
    pad: int = 2,
) -> tuple[np.ndarray, list[np.ndarray]]:
    """生成全图文字蒙版 (H,W) uint8 0/255,并返回检测到的多边形列表。"""
    cv2 = _require_cv2()
    h, w = rgb.shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)
    boxes = detect_text_boxes(rgb, lang=lang)
    if not boxes:
        return mask, boxes

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    for box in boxes:
        x0 = max(int(box[:, 0].min()) - pad, 0)
        y0 = max(int(box[:, 1].min()) - pad, 0)
        x1 = min(int(box[:, 0].max()) + pad, w)
        y1 = min(int(box[:, 1].max()) + pad, h)
        if x1 <= x0 or y1 <= y0:
            continue
        if refine:
            sub = _refine_box(gray[y0:y1, x0:x1], cv2)
            mask[y0:y1, x0:x1] = np.maximum(mask[y0:y1, x0:x1], sub)
        else:
            cv2.fillPoly(mask, [box], 255)
    return mask, boxes


def _box_mask(rgb, gray, box, cv2, refine, pad):
    h, w = rgb.shape[:2]
    x0 = max(int(box[:, 0].min()) - pad, 0)
    y0 = max(int(box[:, 1].min()) - pad, 0)
    x1 = min(int(box[:, 0].max()) + pad, w)
    y1 = min(int(box[:, 1].max()) + pad, h)
    m = np.zeros((h, w), np.uint8)
    if x1 <= x0 or y1 <= y0:
        return m, 0
    if refine:
        m[y0:y1, x0:x1] = _refine_box(gray[y0:y1, x0:x1], cv2)
    else:
        cv2.fillPoly(m, [box], 255)
    return m, (y1 - y0)


def text_masks_split(
    rgb: np.ndarray,
    lang: str = "ch",
    main_min_frac: float = 0.04,
    refine: bool = True,
    pad: int = 2,
) -> tuple[np.ndarray, np.ndarray, int]:
    """按文字框高度分「主文字」(大字)与「辅助文字」(小字)。

    main_min_frac:框高 ≥ 该比例×图高 判为主文字。返回 (main_mask, sub_mask, 框数)。
    """
    cv2 = _require_cv2()
    h, w = rgb.shape[:2]
    main = np.zeros((h, w), np.uint8)
    sub = np.zeros((h, w), np.uint8)
    boxes = detect_text_boxes(rgb, lang=lang)
    if not boxes:
        return main, sub, 0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    thr = main_min_frac * h
    for box in boxes:
        m, bh = _box_mask(rgb, gray, box, cv2, refine, pad)
        if bh <= 0:
            continue
        if bh >= thr:
            main = np.maximum(main, m)
        else:
            sub = np.maximum(sub, m)
    return main, sub, len(boxes)
