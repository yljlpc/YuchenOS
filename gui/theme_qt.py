#!/usr/bin/env python3
"""
gui/theme_qt.py — Aurora DE 融合主题（PySide6/Qt6 版）
=====================================================

从 Aurora DE tokens.css 提取并落地为 Qt 主题系统：
- QPalette + StyleSheet 双重绑定
- 明暗双主题（light/dark）
- 12 强调色预设（DDE/GNOME/Plasma/UKUI/COSMIC）
- 圆角比例统一控制（对应 --radius-scale）

兼容 LingmoUI 风格的主题令牌接口。
"""

from __future__ import annotations
from typing import Dict, Optional

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFont, QBrush, QPainter, QPen, QPalette
from PySide6.QtWidgets import QApplication


# ================================================================
# 设计令牌定义（对照 tokens.css）
# ================================================================

ACCENT_TABLE: Dict[str, dict] = {
    # Breeze/DDE 系
    "blue": {"h": 210, "s": 92, "l": 52},
    "violet": {"h": 262, "s": 78, "l": 62},
    "teal": {"h": 174, "s": 72, "l": 42},
    "orange": {"h": 24, "s": 92, "l": 56},
    "rose": {"h": 344, "s": 78, "l": 58},
    "green": {"h": 148, "s": 60, "l": 42},
    # COSMIC Epoch
    "cosmic-blue": {"h": 217, "s": 100, "l": 62},
    "cosmic-red": {"h": 337, "s": 94, "l": 60},
    "cosmic-purple": {"h": 278, "s": 100, "l": 74},
    "cosmic-cyan": {"h": 187, "s": 53, "l": 53},
    "cosmic-yellow": {"h": 49, "s": 99, "l": 62},
    "cosmic-orange": {"h": 41, "s": 100, "l": 50},
}

THEME_MODES = ["light", "dark"]
ACCENT_NAMES = list(ACCENT_TABLE.keys())


# HSL → RGB helper（纯 Python，零依赖）
def _hsl_to_rgb(h: int, s: float, l: float) -> tuple[int, int, int]:
    s_norm = s / 100.0
    l_norm = l / 100.0
    c = (1 - abs(2 * l_norm - 1)) * s_norm
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = l_norm - c / 2
    if h < 60:
        r, g, b = c, x, 0
    elif h < 120:
        r, g, b = x, c, 0
    elif h < 180:
        r, g, b = 0, c, x
    elif h < 240:
        r, g, b = 0, x, c
    elif h < 300:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    return (round((r + m) * 255), round((g + m) * 255), round((b + m) * 255))


def _hsl_to_qcolor(h: int, s: int, l: int) -> QColor:
    r, g, b = _hsl_to_rgb(h, s, l)
    return QColor(r, g, b)


class QtTheme:
    """Aurora DE 融合主题管理器（PySide6）。
    
    对应 LingmoUI.LingmoTheme 的 Python 绑定实现。
    """
    
    def __init__(self, mode: str = "light", accent: str = "blue"):
        self.mode = mode
        self.accent = accent
        self._palette = None
        self._stylesheet = ""
        self._apply()
    
    def set_mode(self, mode: str) -> None:
        if mode not in THEME_MODES:
            raise ValueError(f"mode must be one of {THEME_MODES}, got {mode!r}")
        self.mode = mode
        self._apply()
    
    def set_accent(self, accent: str) -> None:
        if accent not in ACCENT_NAMES:
            raise ValueError(f"accent must be one of {ACCENT_NAMES}, got {accent!r}")
        self.accent = accent
        self._apply()
    
    def _apply(self) -> None:
        base = _get_base_colors(self.mode)
        ac = ACCENT_TABLE[self.accent]
        color = _hsl_to_qcolor(ac["h"], ac["s"], ac["l"])
        
        # 构建 Qt Palette
        self._palette = QPalette()
        self._palette.setColor(QPalette.Window, QColor(base["bg"]))
        self._palette.setColor(QPalette.WindowText, QColor(base["fg"]))
        self._palette.setColor(QPalette.Base, QColor(base["surface_1"]))
        self._palette.setColor(QPalette.AlternateBase, QColor(base["surface_2"]))
        self._palette.setColor(QPalette.ToolTipBase, color)
        self._palette.setColor(QPalette.ToolTipText, QColor(base["fg_on_dark"]))
        self._palette.setColor(QPalette.Text, QColor(base["fg"]))
        self._palette.setColor(QPalette.Button, QColor(base["surface_1"]))
        self._palette.setColor(QPalette.ButtonText, QColor(base["fg"]))
        self._palette.setColor(QPalette.Highlight, color)
        self._palette.setColor(QPalette.Link, color)
        
        # 功能色
        self.success = QColor(base["success"])
        self.warning = QColor(base["warning"])
        self.danger = QColor(base["danger"])
        self.info = QColor(base["info"])

        # Accent 变体
        self.accent_color = color
        hover_l = min(ac["l"] + 6, 90)
        press_l = max(ac["l"] - 7, 10)
        self.accent_hover = _hsl_to_qcolor(ac["h"], ac["s"], hover_l)
        self.accent_press = _hsl_to_qcolor(ac["h"], ac["s"], press_l)
        
        # 圆角 & 间距（像素值）
        self.radius_sm = 4       # --r-sm ≈ 10px
        self.radius_md = 8       # --r-md ≈ 14px
        self.radius_lg = 12      # --r-lg ≈ 18px
        self.space_xs = 4        # --space-1
        self.space_sm = 8        # --space-2
        self.space_md = 12       # --space-3
        self.space_lg = 16       # --space-4
        
        # 字体
        self.font_title = QFont("Microsoft YaHei", 18, QFont.Bold)
        self.font_body = QFont("Microsoft YaHei", 13)
        self.font_mono = QFont("Cascadia Code", 12)
        
        # 生成 StyleSheet
        self._stylesheet = f"""
            QMainWindow {{ background-color: {base['bg']}; }}
            QLabel {{ color: {base['fg']}; font-size: 13px; }}
            QPushButton {{
                background-color: {color.name()};
                color: white;
                border-radius: {self.radius_md}px;
                padding: 8px 16px;
                font-size: 13px;
            }}
            QPushButton:hover {{ background-color: {self.accent_hover.name()}; }}
            QPushButton:pressed {{ background-color: {self.accent_press.name()}; }}
            QFrame {{ background-color: {base['surface_1']}; border-radius: {self.radius_md}px; }}
            QProgressBar {{
                border: none;
                text-align: center;
                height: 8px;
            }}
            QProgressBar::chunk {{
                background-color: {color.name()};
                border-radius: 4px;
            }}
        """
    
    def apply_to_app(self, app: QApplication) -> None:
        """将主题应用到整个应用程序。"""
        app.setPalette(self._palette)
        app.setStyleSheet(self._stylesheet)

    @property
    def values(self) -> dict:
        """返回主题值字典，兼容 Tkinter 风格的 .values 访问。"""
        base = _get_base_colors(self.mode)
        ac = ACCENT_TABLE[self.accent]
        return {
            "bg": base["bg"],
            "surface_1": base["surface_1"],
            "surface_2": base["surface_2"],
            "surface_3": base["surface_3"],
            "fg": base["fg"],
            "fg_2": base["fg_2"],
            "fg_3": base["fg_3"],
            "fg_on_dark": base["fg_on_dark"],
            "border": base["border"],
            "topbar_bg": base["topbar_bg"],
            "accent": self.accent_color.name(),
            "accent_hover": self.accent_hover.name(),
            "accent_press": self.accent_press.name(),
            "success": base["success"],
            "warning": base["warning"],
            "danger": base["danger"],
            "info": base["info"],
        }


# 辅助函数
def _get_base_colors(mode: str) -> dict:
    """根据模式返回基础配色表。"""
    if mode == "dark":
        return {
            "bg": "#202634",
            "surface_1": "#2a3140",
            "surface_2": "#262d3a",
            "surface_3": "#1e2532",
            "fg": "#eef1f6",
            "fg_2": "#a7b1c1",
            "fg_3": "#727e90",
            "fg_on_dark": "#ffffff",
            "border": "rgba(255, 255, 255, 0.12)",
            "topbar_bg": "rgba(14, 18, 26, 0.56)",
            "success": "#3dd68a",
            "warning": "#f5b960",
            "danger": "#f06a62",
            "info": "#5aa3f0",
        }
    else:
        return {
            "bg": "#f7f8fb",
            "surface_1": "#ffffff",
            "surface_2": "#fafbfd",
            "surface_3": "#f4f5f7",
            "fg": "#1c2430",
            "fg_2": "#566173",
            "fg_3": "#8a95a6",
            "fg_on_dark": "#ffffff",
            "border": "rgba(24, 36, 56, 0.12)",
            "topbar_bg": "rgba(20, 28, 42, 0.40)",
            "success": "#2eb872",
            "warning": "#e9a23b",
            "danger": "#e5544b",
            "info": "#3a8ee6",
        }


# 全局单例
_current_theme: Optional[QtTheme] = None


def get_theme(mode: str = "light", accent: str = "blue") -> QtTheme:
    global _current_theme
    if _current_theme is None or _current_theme.mode != mode or _current_theme.accent != accent:
        _current_theme = QtTheme(mode=mode, accent=accent)
    return _current_theme
