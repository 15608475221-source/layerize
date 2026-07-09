"""Pro 流水线的 6 类语义定义。

优先级数值越小越靠上(PSD 自上而下),也用于互斥分配:
一个像素若被多个类的蒙版命中,归优先级数值最小的类。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SemanticClass:
    key: str
    name_zh: str
    name_en: str
    priority: int            # 越小越靠上;互斥分配时优先
    gemini_desc: str         # 传给 Gemini 的 "keep ONLY <desc>"
    is_background: bool = False


# 5 个前景类 + 1 个背景类。优先级/堆叠顺序(上→下):
# Logo > 主文字 > 辅助文字 > 装饰 > 核心主体 > 背景
FOREGROUND: list[SemanticClass] = [
    SemanticClass(
        key="logo", name_zh="Logo标识", name_en="Logo", priority=1,
        gemini_desc=(
            "ONLY the brand logos, app icons, watermarks and small symbol/emblem marks "
            "(graphic identity marks, NOT ordinary text)"
        ),
    ),
    SemanticClass(
        key="maintext", name_zh="主文字", name_en="MainText", priority=2,
        gemini_desc=(
            "ONLY the large headline / main title / primary slogan text (the biggest, most "
            "prominent typography); exclude small captions and body text"
        ),
    ),
    SemanticClass(
        key="subtext", name_zh="辅助文字", name_en="SubText", priority=3,
        gemini_desc=(
            "ONLY the small auxiliary text: captions, body copy, annotations, labels, "
            "parameter/spec text; exclude the large headline title"
        ),
    ),
    SemanticClass(
        key="decoration", name_zh="装饰", name_en="Decoration", priority=4,
        gemini_desc=(
            "ONLY the decorative graphic elements: ornamental shapes, lines, glows, sparkles, "
            "special effects, patterns and textures; exclude the main subject, all text and logos"
        ),
    ),
    SemanticClass(
        key="subject", name_zh="核心主体", name_en="Subject", priority=5,
        gemini_desc=(
            "ONLY the single core subject of the image (the main person / character / central "
            "product / main object); exclude all text, logos, decorations and background"
        ),
    ),
]

BACKGROUND = SemanticClass(
    key="background", name_zh="背景", name_en="Background", priority=6,
    gemini_desc="", is_background=True,
)

# 自上而下(优先级升序)
STACK_TOP_TO_BOTTOM: list[SemanticClass] = sorted(
    FOREGROUND + [BACKGROUND], key=lambda c: c.priority
)
