"""稳健解析 Windows 桌面路径(处理 OneDrive 重定向)。

Windows 的桌面可能被 OneDrive 接管,真实路径不一定是 %USERPROFILE%\\Desktop。
优先读取注册表 Shell Folders 中的 Desktop 项,失败再回退常见位置。
"""

from __future__ import annotations

import os
from pathlib import Path


def _from_registry() -> Path | None:
    try:
        import winreg  # 仅 Windows 可用
    except ImportError:
        return None
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
        )
        try:
            value, _ = winreg.QueryValueEx(key, "Desktop")
        finally:
            winreg.CloseKey(key)
        # 值里可能含 %USERPROFILE% 等环境变量
        expanded = os.path.expandvars(value)
        p = Path(expanded)
        if p.is_dir():
            return p
    except OSError:
        return None
    return None


def desktop_dir() -> Path:
    """返回当前用户桌面目录的绝对路径(保证存在)。"""
    p = _from_registry()
    if p is not None:
        return p

    candidates = []
    userprofile = os.environ.get("USERPROFILE")
    onedrive = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer")
    if onedrive:
        candidates.append(Path(onedrive) / "Desktop")
    if userprofile:
        candidates.append(Path(userprofile) / "OneDrive" / "Desktop")
        candidates.append(Path(userprofile) / "Desktop")
    candidates.append(Path.home() / "Desktop")

    for c in candidates:
        if c.is_dir():
            return c

    # 兜底:用 home/Desktop 并创建
    fallback = Path.home() / "Desktop"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback
