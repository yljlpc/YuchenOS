#!/usr/bin/env python3
"""
gui/icon_engine.py — YuchenOS 图标引擎
========================================
基于 LingmoUI / elementary OS / Breeze 图标设计规范：
- 48x48 画布，stroke-width: 2px，rounded corners
- 语义色 token：accent(蓝), success(绿), warning(黄), danger(红)
- 统一的视觉权重与间距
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
    """图标引擎 — 加载/缓存/渲染 SVG 图标为 QIcon"""

    def __init__(self, icon_dir: str = None):
        self._icon_dir = icon_dir or os.path.join(os.path.dirname(__file__), "icons")
        self._cache: Dict[str, dict] = {}
        self._load_registry()

    def _load_registry(self):
        """加载图标注册表"""
        manifest_path = os.path.join(self._icon_dir, "manifest.json")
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
        """获取图标对象"""
        try:
            from PySide6.QtGui import QIcon
        except ImportError:
            return None

        cache_key = f"{name}_{color}_{size}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        svg_path = self._find_svg(name)
        if not svg_path:
            return QIcon()

        icon = self._svg_to_qicon(svg_path, color, size)
        self._cache[cache_key] = icon
        return icon

    def _find_svg(self, name: str) -> Optional[str]:
        """查找 SVG 文件"""
        search_dirs = [self._icon_dir]
        enhanced_dir = os.path.join(self._icon_dir, "enhanced")
        if os.path.exists(enhanced_dir):
            search_dirs.append(enhanced_dir)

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

    def _svg_to_qicon(self, svg_path: str, color: str, size: int) -> "QIcon":
        """将 SVG 文件转换为带颜色的 QIcon"""
        from PySide6.QtGui import QIcon, QPixmap
        from PySide6.QtCore import Qt

        with open(svg_path, 'r', encoding='utf-8') as f:
            svg_content = f.read()

        colored_svg = self._apply_color(svg_content, color)
        b64 = base64.b64encode(colored_svg.encode()).decode()
        header = f"data:image/svg+xml;base64,{b64}".encode()

        pm = QPixmap(size, size)
        pm.loadFromData(header)
        if pm.isNull():
            # fallback: 尝试不带base64的方式
            temp_path = os.path.join("/tmp", f"yuchenos_icon_{hash(svg_path)}_{color}.svg")
            with open(temp_path, 'w') as tf:
                tf.write(colored_svg)
            pm.load(temp_path)
            try:
                os.remove(temp_path)
            except:
                pass

        if pm.isNull():
            return QIcon()

        return QIcon(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    @staticmethod
    def _apply_color(svg: str, color: str) -> str:
        """在 SVG 中替换 currentColor 和颜色属性"""
        # 替换 stroke="currentColor" → 实际颜色
        svg = svg.replace('stroke="currentColor"', f'stroke="{color}"')
        # 替换 fill="currentColor" → 实际颜色  
        svg = svg.replace('fill="currentColor"', f'fill="{color}"')
        # 移除未使用的颜色定义
        svg = re.sub(r'stroke="#[^"]*?"(?![^<]*</g>)', f'stroke="{color}"', svg)
        return svg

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
