"""补全 / 背景重建:gpt-image-2(images.edit)为主,cv2.inpaint 兜底。

约定:hole_mask 为 uint8 (H,W),非零=需要填充的空洞区域。
两种引擎都返回与输入同尺寸的 RGB ndarray(已填充空洞)。
"""

from __future__ import annotations

import base64
import io

import numpy as np

from .config import GatewayConfig


def _require_cv2():
    try:
        import cv2
    except ImportError as e:  # pragma: no cover
        raise SystemExit("缺少依赖 opencv-python。请运行:\n  pip install opencv-python") from e
    return cv2


def cv2_inpaint(rgb: np.ndarray, hole_mask: np.ndarray, radius: int = 4) -> np.ndarray:
    """OpenCV Telea 算法局部修复,严格保持原始分辨率。"""
    cv2 = _require_cv2()
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    m = (hole_mask > 0).astype(np.uint8) * 255
    filled = cv2.inpaint(bgr, m, radius, cv2.INPAINT_TELEA)
    return cv2.cvtColor(filled, cv2.COLOR_BGR2RGB)


_SUPPORTED_SIZES = {
    "square": "1024x1024",
    "landscape": "1536x1024",
    "portrait": "1024x1536",
}


def _pick_size(w: int, h: int) -> str:
    ar = w / h
    if ar > 1.2:
        return _SUPPORTED_SIZES["landscape"]
    if ar < 0.83:
        return _SUPPORTED_SIZES["portrait"]
    return _SUPPORTED_SIZES["square"]


def _png_bytes(arr: np.ndarray) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def gpt_inpaint(
    rgb: np.ndarray,
    hole_mask: np.ndarray,
    config: GatewayConfig,
    prompt: str | None = None,
) -> np.ndarray:
    """调用网关的 images/edit 端点重建空洞区域,仅把生成像素合成回空洞。

    注意:网易雷火网关的路径是 /v1/images/edit(单数),与 OpenAI 官方 SDK 的
    /v1/images/edits(复数)不同,因此这里用 requests 直接构造 multipart 请求,
    不走 SDK 的默认路由。其余像素严格保留原图,API 改变整图分辨率/细节也不影响背景。
    """
    import requests
    from PIL import Image

    if not config.is_ready:
        raise RuntimeError("未配置 API Key,无法使用 gpt 引擎。")
    if not config.base_url:
        raise RuntimeError("未配置 base_url,无法使用 gpt 引擎。")

    h, w = rgb.shape[:2]
    prompt = prompt or (
        "Fill the transparent (masked) regions by seamlessly extending the surrounding "
        "background texture and colors. Do not add any new objects, people, text, logos, "
        "or decorations. Keep it a clean, continuous background."
    )

    # mask 中 alpha=0 的像素会被重绘,其余保留(与 OpenAI 约定一致)。
    mask_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    mask_rgba[..., 3] = np.where(hole_mask > 0, 0, 255).astype(np.uint8)

    url = config.base_url.rstrip("/") + "/images/edits"  # 标准 OpenAI 复数路由
    files = {
        "image": ("image.png", _png_bytes(rgb), "image/png"),
        "mask": ("mask.png", _png_bytes(mask_rgba), "image/png"),
    }
    data = {
        "model": config.model,
        "prompt": prompt,
        "n": "1",
        "size": _pick_size(w, h),
        # 注意:gpt-image 系列不接受 response_format(总是返回 b64_json),故不传
    }
    headers = {"Authorization": f"Bearer {config.api_key}"}
    r = requests.post(url, headers=headers, files=files, data=data, timeout=180)
    if r.status_code >= 400:
        raise RuntimeError(f"网关返回 {r.status_code}: {r.text[:300]}")
    payload = r.json()
    item = payload["data"][0]
    if item.get("b64_json"):
        gen_bytes = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        gen_bytes = requests.get(item["url"], timeout=120).content
    else:
        raise RuntimeError(f"网关响应缺少图像数据: {str(payload)[:300]}")

    gen = Image.open(io.BytesIO(gen_bytes)).convert("RGB")
    gen = gen.resize((w, h), Image.LANCZOS)
    gen_arr = np.asarray(gen)

    out = rgb.copy()
    sel = hole_mask > 0
    out[sel] = gen_arr[sel]
    return out


def reconstruct_background(
    rgb: np.ndarray,
    hole_mask: np.ndarray,
    engine: str,
    config: GatewayConfig,
    prompt: str | None = None,
) -> tuple[np.ndarray, str]:
    """按引擎重建背景,返回 (RGB, 实际使用的引擎)。gpt 失败自动回退 cv2。"""
    if engine == "none":
        return rgb.copy(), "none"
    if engine == "gpt":
        try:
            return gpt_inpaint(rgb, hole_mask, config, prompt=prompt), "gpt"
        except Exception as e:  # noqa: BLE001 — 网关问题不应中断整体流程
            print(f"  ! gpt 引擎失败({e}),回退 cv2.inpaint。")
            return cv2_inpaint(rgb, hole_mask), "cv2(fallback)"
    return cv2_inpaint(rgb, hole_mask), "cv2"
