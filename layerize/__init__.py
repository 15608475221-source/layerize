"""layerize — 图片自动分层 → 分层 PSD 导出工具。

输入一张 PNG/JPG,自动拆分为文字 / 主体 / 装饰 / 背景图层,
对空洞用 gpt-image-2(或 cv2)补全,导出可在 Photoshop 编辑的分层 PSD。
"""

__version__ = "0.1.0"
