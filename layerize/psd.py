"""用 pytoshop 把多个 RGBA 图层组装为分层 PSD(命名图层,保留原始尺寸)。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _require_pytoshop():
    try:
        from pytoshop.user import nested_layers
        from pytoshop import enums
    except ImportError as e:  # pragma: no cover
        raise SystemExit("缺少依赖 pytoshop。请运行:\n  pip install pytoshop") from e
    return nested_layers, enums


@dataclass
class Layer:
    name: str
    rgba: np.ndarray  # (H, W, 4) uint8
    visible: bool = True


def _to_image_layer(layer: Layer, nested_layers, enums):
    h, w = layer.rgba.shape[:2]
    rgba = layer.rgba
    if rgba.shape[2] == 3:  # 补 alpha
        a = np.full((h, w), 255, dtype=np.uint8)
        rgba = np.dstack([rgba, a])
    channels = {
        0: np.ascontiguousarray(rgba[:, :, 0]),
        1: np.ascontiguousarray(rgba[:, :, 1]),
        2: np.ascontiguousarray(rgba[:, :, 2]),
        -1: np.ascontiguousarray(rgba[:, :, 3]),  # -1 = 透明通道
    }
    return nested_layers.Image(
        name=layer.name,
        visible=layer.visible,
        opacity=255,
        top=0,
        left=0,
        bottom=h,
        right=w,
        channels=channels,
        color_mode=enums.ColorMode.rgb,
    )


def write_psd(layers_top_to_bottom: list[Layer], size_hw: tuple[int, int], out_path: str) -> None:
    """layers_top_to_bottom:列表首元素为最上层。size_hw=(H, W)。"""
    nested_layers, enums = _require_pytoshop()
    h, w = size_hw
    image_layers = [_to_image_layer(l, nested_layers, enums) for l in layers_top_to_bottom]
    psd = nested_layers.nested_layers_to_psd(
        image_layers,
        color_mode=enums.ColorMode.rgb,
        size=(w, h),  # 注意:pytoshop 源码实为 (width, height),与其文档字符串相反
        compression=enums.Compression.raw,  # 避开 pytoshop RLE 的 packbits 缺失问题
    )
    with open(out_path, "wb") as f:
        psd.write(f)
