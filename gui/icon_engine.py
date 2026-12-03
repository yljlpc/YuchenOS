#!/usr/bin/env python3
"""
gui/icon_engine.py — YuchenOS 图标引擎
========================================
设计规范：MIUI/HyperOS 风格（已锁定 v1.0）
- 48x48 画布，圆角正方形 rx=12，对角线渐变背景
- 白色线性图标 stroke-width=1.5，fill="none"
- 轻微阴影 feDropShadow
- 12 色固定调色板（详见 docs/ICON_SPEC.md）
"""
from __future__ import annotations
import os
import sys
import re
import base64
from typing import Dict, Optional, Tuple

# 支持路径
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


class IconColor:
    """语义颜色 token（与 Aurora DE 主题对齐）"""
    ACCENT = "#2e5cf6"      # 主色蓝色
    SUCCESS = "#17a359"     # 成功绿色
    WARNING = "#ffc107"     # 警告黄色
    DANGER = "#e5544b"      # 危险红色
    FG_PRIMARY = "#202124"  # 主文本
    FG_SECONDARY = "#5f6368" # 次文本
    BG_SURFACE = "#ffffff"   # 表面白
    BG_INVERSE = "#202124"   # 反色背景


class IconEngine:
    """图标引擎 — 加载/缓存/渲染 SVG 图标为 QIcon
    
    默认使用 gui/icons/ui_style/ 目录下的 MIUI 风格图标。
    """

    def __init__(self, icon_dir: str = None):
        self._icon_dir = icon_dir or os.path.join(os.path.dirname(__file__), "icons", "ui_style")
        self._cache: Dict[str, dict] = {}
        self._load_registry()

    def _load_registry(self):
        """加载图标注册表"""
        manifest_path = os.path.join(self._icon_dir, "..", "manifest.json")
        if os.path.exists(manifest_path):
            import json
            try:
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for item in data.get('icons', []):
                        self._cache[item['label']] = item
            except Exception:
                pass

    def get_icon(self, name: str, color: str = IconColor.ACCENT, size: int = 24) -> "QIcon":
        """获取图标对象
        
        Args:
            name: 图标名称（对应 ui_style/*.svg 文件名）
            color: 颜色覆盖（MIUI 图标自带渐变，此参数仅作备选）
            size: 目标尺寸
        
        Returns:
            QIcon 对象，未找到时返回空 QIcon
        """
        try:
            from PySide6.QtGui import QIcon
        except ImportError:
            return None

        cache_key = f"{name}_{size}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        svg_path = self._find_svg(name)
        if not svg_path:
            return QIcon()

        icon = self._svg_to_qicon(svg_path, size)
        self._cache[cache_key] = icon
        return icon

    def _find_svg(self, name: str) -> Optional[str]:
        """查找 SVG 文件，优先从 ui_style 目录查找"""
        search_dirs = [
            self._icon_dir,  # gui/icons/ui_style/
            os.path.join(self._icon_dir, ".."),  # gui/icons/
        ]

        patterns = [
            f"{name}.svg",
            f"*{name}*.svg",
        ]
        for d in search_dirs:
            if not os.path.exists(d):
                continue
            for pattern in patterns:
                matches = [f for f in os.listdir(d) if pattern.replace('*', '') in f and f.endswith('.svg')]
                if matches:
                    return os.path.join(d, matches[0])
        return None

    def _svg_to_qicon(self, svg_path: str, size: int) -> "QIcon":
        """将 SVG 文件转换为 QIcon（保持原有渐变色）"""
        from PySide6.QtGui import QIcon, QPixmap
        from PySide6.QtCore import Qt

        with open(svg_path, 'r', encoding='utf-8') as f:
            svg_content = f.read()

        b64 = base64.b64encode(svg_content.encode()).decode()
        header = f"data:image/svg+xml;base64,{b64}".encode()

        pm = QPixmap(size, size)
        pm.loadFromData(header)
        if pm.isNull():
            temp_path = os.path.join("/tmp", f"yuchenos_icon_{hash(svg_path)}.svg")
            with open(temp_path, 'w') as tf:
                tf.write(svg_content)
            pm.load(temp_path)
            try:
                os.remove(temp_path)
            except:
                pass

        if pm.isNull():
            return QIcon()

        return QIcon(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def get_all_icons(self) -> list:
        """返回所有已注册的图标"""
        return list(self._cache.keys())


def create_button_with_icon(text: str, icon_name: str, engine: IconEngine = None,
                             color: str = IconColor.ACCENT, size: int = 20) -> tuple:
    """便捷函数：创建带图标的按钮
    
    Returns:
        (QPushButton, QIcon) 对
    """
    if engine is None:
        engine = IconEngine()
    
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtCore import QSize
    
    btn = QPushButton(text)
    icon = engine.get_icon(icon_name, color, size)
    if not icon.isNull():
        btn.setIcon(icon)
        btn.setIconSize(QSize(size, size))
    
    return btn


def create_toolbar_actions(wizard_instance, engine: IconEngine = None) -> dict:
    """为向导实例创建工具栏操作映射
    
    Args:
        wizard_instance: Wizard 实例（用于访问阶段状态）
        engine: 图标引擎实例
    
    Returns:
        dict: stage_key -> (title, icon_name, help_text)
    """
    if engine is None:
        engine = IconEngine()
    
    stages = {
        "WELCOME": ("欢迎", "welcome", "开始安装向导"),
        "LANGUAGE": ("语言", "language", "选择系统语言"),
        "KEYMAP": ("键盘布局", "keyboard", "配置键盘类型"),
        "DISK": ("磁盘分区", "disk", "选择目标磁盘"),
        "MIRROR": ("软件源", "mirror", "配置安装源"),
        "USER": ("创建用户", "user", "设置管理员账户"),
        "ADVANCED": ("高级选项", "advanced", "高级配置"),
        "PERIPHERAL": ("设备体检", "peripheral", "检查外设兼容性"),
        "INSTALL": ("确认安装", "install", "执行安装"),
        "DONE": ("完成", "done", "安装完成"),
    }
    
    return stages
