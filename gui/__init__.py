#!/usr/bin/env python3
"""
gui — YuchenOS 图形安装器包入口
================================

PySide6/Qt6 前端（Wayland 原生）：
- gui/main_qt.py   主界面
- gui/components_qt.py  组件库
- gui/theme_qt.py  主题引擎
- gui/icon_engine.py  图标引擎

主题 API（gui.theme_qt）按需惰性导出：导入 gui 包本身不强制
加载 PySide6。
"""

__version__ = "1.5.0"

__all__ = ["QtTheme", "get_theme", "reset_theme"]


def __getattr__(name: str):
    """PEP 562 惰性导出：只有真正访问 Qt 主题 API 时才导入 PySide6。"""
    if name in ("QtTheme", "get_theme", "reset_theme"):
        from gui.theme_qt import QtTheme, get_theme, reset_theme
        if name == "QtTheme":
            return QtTheme
        if name == "get_theme":
            return get_theme
        return reset_theme
    raise AttributeError(f"module 'gui' has no attribute {name!r}")
