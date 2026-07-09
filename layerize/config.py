"""配置:从环境变量 / .env / CLI 读取 OpenAI 兼容网关的 base_url 与 API Key。

优先级:CLI 参数 > 环境变量 / .env 文件。
默认环境变量名:OPENAI_API_KEY、OPENAI_BASE_URL。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv() -> None:
    """极简 .env 加载:只在对应环境变量尚未设置时填入,不覆盖已有值。

    避免引入额外依赖(python-dotenv)。从当前工作目录及其父目录、
    以及本包所在项目根目录查找 .env。
    """
    candidates = []
    cwd = Path.cwd()
    candidates.append(cwd / ".env")
    candidates.extend(p / ".env" for p in cwd.parents)
    candidates.append(Path(__file__).resolve().parent.parent / ".env")

    seen = set()
    for env_path in candidates:
        key = str(env_path)
        if key in seen:
            continue
        seen.add(key)
        if not env_path.is_file():
            continue
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, _, value = line.partition("=")
            name = name.strip()
            value = value.strip().strip('"').strip("'")
            if name and name not in os.environ:
                os.environ[name] = value


@dataclass
class GatewayConfig:
    api_key: str | None
    base_url: str | None
    model: str = "gpt-image-2"

    @property
    def is_ready(self) -> bool:
        return bool(self.api_key)


def load_config(
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    api_key_env: str = "OPENAI_API_KEY",
    base_url_env: str = "OPENAI_BASE_URL",
) -> GatewayConfig:
    """加载网关配置。CLI 显式传入的值优先,其次环境变量 / .env。"""
    _load_dotenv()
    return GatewayConfig(
        api_key=api_key or os.environ.get(api_key_env),
        base_url=base_url or os.environ.get(base_url_env),
        model=model or os.environ.get("OPENAI_IMAGE_MODEL", "gpt-image-2"),
    )
