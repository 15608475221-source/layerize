"""Gemini generateContent 客户端:图像生成/编辑(如 gemini-3-pro-image)。

与 OpenAI 协议不同,走 Google 的 generateContent 格式:
  POST {base}/v1beta/models/{model}:generateContent
请求体 contents[].parts[] 含 text 与 inline_data(base64 图像);
返回   candidates[0].content.parts[].inline_data.data(base64 图像)。
"""

from __future__ import annotations

import base64
import io

import numpy as np


def _png_b64(arr: np.ndarray) -> str:
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def generate_image(
    rgb: np.ndarray,
    prompt: str,
    *,
    base_url: str,
    api_key: str,
    model: str = "gemini-3-pro-image",
    timeout: int = 300,
    aspect_ratio: str | None = None,
    image_size: str | None = None,
) -> np.ndarray:
    """发送图片 + 提示词,返回模型生成/编辑后的图像 ndarray(RGB 或 RGBA)。

    base_url 形如 https://ai.leihuo.netease.com/v1beta
    aspect_ratio 形如 "3:4" 时,请求输出该宽高比(避免方形输出导致变形)。
    image_size 取 "1K"/"2K"/"4K"(Nano Banana Pro 输出分辨率档位);不传则默认 1K。
    """
    import requests
    from PIL import Image

    url = f"{base_url.rstrip('/')}/models/{model}:generateContent"
    gen_cfg = {"responseModalities": ["IMAGE"]}
    img_cfg = {}
    if aspect_ratio:
        img_cfg["aspectRatio"] = aspect_ratio
    if image_size:
        img_cfg["imageSize"] = image_size
    if img_cfg:
        gen_cfg["imageConfig"] = img_cfg
    body = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/png", "data": _png_b64(rgb)}},
                ]
            }
        ],
        "generationConfig": gen_cfg,
    }
    # 网关多用 Bearer;Google 官方用 x-goog-api-key。两者都带,提高兼容性。
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "x-goog-api-key": api_key,
    }
    r = requests.post(url, json=body, headers=headers, timeout=timeout)
    if r.status_code >= 400:
        raise RuntimeError(f"Gemini 返回 {r.status_code}: {r.text[:400]}")

    data = r.json()

    # 检查是否被内容审查拦截
    fb = data.get("promptFeedback") or data.get("error") or {}
    if fb:
        block = fb.get("blockReason", "")
        if block:
            if "PROHIBITED" in block or "RECITATION" in block or "COPYRIGHT" in block:
                raise RuntimeError(f"图片被 Gemini 安全拦截: 该图可能为版权内容,无法生成。(blockReason={block})")
            if "SAFETY" in block:
                raise RuntimeError(f"图片被 Gemini 安全拦截: 该图触发内容安全过滤。(blockReason={block})")
            raise RuntimeError(f"图片被 Gemini 安全拦截: {block}。请尝试更换图片或改用 gpt-image-2 引擎。")

    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Gemini 响应结构异常: {str(data)[:400]}") from e

    for part in parts:
        inline = part.get("inline_data") or part.get("inlineData")
        if inline and inline.get("data"):
            img_bytes = base64.b64decode(inline["data"])
            return np.asarray(Image.open(io.BytesIO(img_bytes)))

    texts = " ".join(p.get("text", "") for p in parts)
    raise RuntimeError("Gemini 未返回图像。文本响应:" + texts[:300])


def cutout_subject(
    rgb: np.ndarray,
    *,
    base_url: str,
    api_key: str,
    model: str = "gemini-3-pro-image",
    subject_desc: str = "the main foreground subject",
    target_size: tuple[int, int] | None = None,
    key_thresh: float = 90.0,
):
    """用 Gemini 抠主体:让模型换纯绿背景,再色键转真 alpha。

    subject_desc:精确描述要保留的主体(如 "the central basketball player character"),
      默认 "the main foreground subject"。在密集海报上务必指明,否则模型会保留全部内容。
    返回 (rgb, alpha):rgb 为模型重绘的主体图(去绿后),alpha 为 0/255 蒙版。
    若给定 target_size=(W,H),会把两者缩放到该尺寸。
    注意:Gemini 是重绘,主体非原图逐像素,且可能轻微位移/变形。
    """
    import cv2

    prompt = (
        f"Keep ONLY {subject_desc}. Replace EVERYTHING else — including all other text, "
        "logos, panels, borders, decorations and the background — with a solid, uniform, "
        "pure chroma-key green (#00FF00). Keep the kept subject in its exact original "
        "position, shape and appearance. The green must be flat, no gradients or shadows."
    )
    out = generate_image(rgb, prompt, base_url=base_url, api_key=api_key, model=model)
    if out.ndim == 3 and out.shape[2] == 4:
        out = out[:, :, :3]

    green = np.array([0, 255, 0], dtype=np.int16)
    dist = np.linalg.norm(out.astype(np.int16) - green, axis=2)
    alpha = (dist > key_thresh).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, k)
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_CLOSE, k)

    if target_size is not None:
        out = cv2.resize(out, target_size, interpolation=cv2.INTER_LANCZOS4)
        alpha = cv2.resize(alpha, target_size, interpolation=cv2.INTER_LINEAR)
    return out, alpha


def class_mask(
    rgb: np.ndarray,
    class_desc: str,
    *,
    base_url: str,
    api_key: str,
    model: str = "gemini-3-pro-image",
    target_size: tuple[int, int] | None = None,
    key_thresh: float = 90.0,
    attempt: int = 0,
) -> np.ndarray:
    """让 Gemini「只保留某语义类、其余置纯绿」,色键转该类的二值蒙版(0/255)。

    只返回蒙版(像素由调用方套到原图上,保证忠实)。attempt>0 时用变体提示词重跑。
    target_size=(W,H) 时蒙版缩放到该尺寸。
    """
    import cv2

    variants = [
        "Keep the kept pixels in their exact original position, shape and appearance.",
        "Be precise at the boundaries; do not leave any of the kept element tinted green.",
        "Include every part of the kept element, even thin strokes and faint edges.",
    ]
    hint = variants[attempt % len(variants)]
    prompt = (
        f"Keep ONLY {class_desc}. Replace EVERYTHING else in the image with a solid, uniform, "
        f"pure chroma-key green (#00FF00) — flat, no gradients, no shadows. {hint} "
        "If the requested element does not appear in the image, output an all-green image."
    )
    out = generate_image(rgb, prompt, base_url=base_url, api_key=api_key, model=model)
    if out.ndim == 3 and out.shape[2] == 4:
        out = out[:, :, :3]
    elif out.ndim == 2:
        out = np.dstack([out] * 3)

    green = np.array([0, 255, 0], dtype=np.int16)
    dist = np.linalg.norm(out.astype(np.int16) - green, axis=2)
    alpha = (dist > key_thresh).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, k)
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_CLOSE, k)

    if target_size is not None:
        alpha = cv2.resize(alpha, target_size, interpolation=cv2.INTER_NEAREST)
    return alpha


def gemini_base_from_openai(openai_base: str | None) -> str:
    """从 OpenAI 风格 base_url 推导 Gemini base(同主机 + /v1beta)。"""
    default_host = "https://ai.leihuo.netease.com"
    if not openai_base:
        return default_host + "/v1beta"
    # 去掉末尾的 /v1 等路径,只取协议+主机
    from urllib.parse import urlparse

    u = urlparse(openai_base)
    host = f"{u.scheme}://{u.netloc}" if u.scheme and u.netloc else default_host
    return host + "/v1beta"
